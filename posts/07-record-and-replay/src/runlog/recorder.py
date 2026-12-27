"""Writes down one run while it happens, and checks it as it goes.

The recorder is the only writer of a run. It listens in three places, because none of them
hears everything: hooks (each tool call, and what our own hooks decided), the message stream
(calls that the CLI turned down by itself, thinking, checkpoints and the result), and the
program (facts).
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime
from importlib.metadata import version as package_version
from typing import Any, Protocol, cast
from uuid import uuid4

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    Message,
    ResultMessage,
    SystemMessage,
    TaskStartedMessage,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from claude_agent_sdk._cli_version import __cli_version__

from runlog.calls import ingest
from runlog.events import (
    AgentStarted,
    AgentStopped,
    AnyEvent,
    Checkpoint,
    Fact,
    Finding,
    Purpose,
    RunEnded,
    RunStarted,
    StopRefused,
    Thinking,
    ToolFailed,
    ToolFinished,
    ToolRefused,
    ToolRejected,
    ToolRequested,
)
from runlog.redact import Redactor
from runlog.rules import Rule, find
from runlog.store import RunLog

Hook = Callable[[HookInput, str | None, HookContext], Awaitable[HookJSONOutput]]


class Probe(Protocol):
    """What the program can say about the work at any moment."""

    def version(self) -> str: ...
    def files(self) -> Mapping[str, bytes]: ...
    def open_items(self) -> list[str]: ...


def new_run_id() -> str:
    """32 hex digits, so that it can also serve as an OpenTelemetry trace id."""
    return uuid4().hex


class Recorder:
    def __init__(
        self,
        log: RunLog,
        run_id: str,
        redactor: Redactor,
        rules: Sequence[Rule],
        *,
        on_finding: Callable[[Finding], None] = lambda finding: None,
        purpose: Purpose = "live",
        parent_run_id: str | None = None,
    ) -> None:
        self.log = log
        self.run_id = run_id
        self.session_id: str | None = None
        self._redactor = redactor
        self._rules = rules
        self._on_finding = on_finding
        self.purpose: Purpose = purpose
        self._parent = parent_run_id
        self._probe: Probe | None = None
        self._result: ResultMessage | None = None
        self._saved: str | None = None  # the version whose files are stored
        self._events: list[AnyEvent] = []
        self._asked: set[str] = set()  # calls that are on record
        self._settled: set[str] = set()  # and those whose outcome is
        self._named: dict[str, str] = {}  # call id to tool name, from the message stream
        self._agents: dict[str, str] = {}  # the call that started a subagent, to its id

    # --- writing --------------------------------------------------------------------------

    def _write(self, kind: Callable[..., AnyEvent], **data: Any) -> None:
        clean = _printable(self._redactor.json(data))
        event = kind(seq=len(self._events), at=datetime.now(UTC), **clean)
        self._events.append(event)
        self.log.append(event)
        if isinstance(event, Finding):
            self._on_finding(event)
            return
        for finding in find(self._events, self._rules):
            self._write(Finding, **finding.model_dump(exclude={"seq", "at", "kind"}))

    def start(self, job: Mapping[str, Any], folder: str, probe: Probe) -> None:
        self._probe = probe
        self.log.begin()
        version = probe.version()
        self._saved = version
        self._write(
            RunStarted,
            run_id=self.run_id,
            purpose=self.purpose,
            parent_run_id=self._parent,
            job=dict(job),
            folder=folder,
            files=self._store_files(probe.files()),
            version=version,
            software={
                "claude-agent-sdk": package_version("claude-agent-sdk"),
                "claude-code": __cli_version__,
            },
        )

    def _store_files(self, files: Mapping[str, bytes]) -> dict[str, str]:
        return {
            name: self.log.put(self._redactor.text(data.decode("utf-8", "surrogateescape")))
            for name, data in files.items()
        }

    def fact(self, name: str, /, **data: Any) -> None:
        self._write(Fact, name=name, data=data)

    def finish(
        self, *, report: dict[str, Any] | None, is_delivered: bool, crash: str | None
    ) -> None:
        """Write the end. ``crash`` names the exception, if the run ended with one."""
        result = self._result
        self._write(
            RunEnded,
            subtype=result.subtype if result and not crash else crash or "no result",
            is_error=crash is not None or result is None or result.is_error,
            api_status=result.api_error_status if result else None,
            session_id=self.session_id,
            cost_usd=result.total_cost_usd if result else None,
            report=report,
            is_delivered=is_delivered,
            open_items=self._probe.open_items() if self._probe else None,
            version=self._version(),
        )

    def close(self) -> None:
        """Clean up what the CLI wrote. Call it in a ``finally``: it holds secrets until then."""
        if self._probe is not None:
            ingest(self.log, self._redactor)
            self.log.end()

    @property
    def findings(self) -> list[Finding]:
        return [event for event in self._events if isinstance(event, Finding)]

    def _version(self) -> str | None:
        return self._probe.version() if self._probe else None

    # --- listening ------------------------------------------------------------------------

    def wrap(self, options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        """The same options, with an ear at every hook."""
        hooks = {
            name: [
                dataclasses.replace(m, hooks=[self._heard(h) for h in m.hooks]) for m in matchers
            ]
            for name, matchers in (options.hooks or {}).items()
        }
        for name in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
            # A call that can't be written down doesn't happen.
            mine = HookMatcher(hooks=[self._listen], on_failure="block")
            hooks[cast(Any, name)] = [mine, *hooks.get(cast(Any, name), [])]
        for name in ("SubagentStart", "SubagentStop"):
            mine = HookMatcher(hooks=[self._listen])
            hooks[cast(Any, name)] = [mine, *hooks.get(cast(Any, name), [])]
        env = {**options.env, "OTEL_LOG_RAW_API_BODIES": f"file:{self.log.raw}"}
        # Without this, a subagent's thinking and its last words never reach the stream.
        return dataclasses.replace(options, hooks=hooks, env=env, forward_subagent_text=True)

    def _heard(self, hook: Hook) -> Hook:
        """Wrap one of our hooks, so that its decision is written down with its reason."""

        async def wrapped(
            data: HookInput, tool_use_id: str | None, context: HookContext
        ) -> HookJSONOutput:
            self._note_request(data)
            try:
                answer = await hook(data, tool_use_id, context)
            except Exception as exc:
                if data["hook_event_name"] == "PreToolUse":
                    self._refused(data, f"the hook itself failed: {type(exc).__name__}", False)
                raise
            self._note_decision(data, cast(dict[str, Any], answer or {}))
            return answer

        return wrapped

    async def _listen(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        agent = data.get("agent_id")
        match data["hook_event_name"]:
            case "PreToolUse":
                self._note_request(data)
            case "PostToolUse":
                self._settled.add(data["tool_use_id"])
                self._write(
                    ToolFinished,
                    agent=agent,
                    call_id=data["tool_use_id"],
                    tool=data["tool_name"],
                    output=self._blob(data["tool_response"]),
                    files=self._new_files(),
                    version=self._version(),
                    milliseconds=data.get("duration_ms"),
                )
            case "PostToolUseFailure":
                self._settled.add(data["tool_use_id"])
                self._write(
                    ToolFailed,
                    agent=agent,
                    call_id=data["tool_use_id"],
                    tool=data["tool_name"],
                    error=data["error"],
                    version=self._version(),
                )
            case "SubagentStart":
                self._write(AgentStarted, agent=agent, name=data["agent_type"])
            case "SubagentStop":
                last = data.get("last_assistant_message", "")
                self._write(AgentStopped, agent=agent, name=data["agent_type"], last_message=last)
        return {}

    def _new_files(self) -> str | None:
        """Store the files, if this call changed any. The CLI waits for this hook meanwhile."""
        if self._probe is None or (version := self._probe.version()) == self._saved:
            return None
        self._saved = version
        return self.log.put(json.dumps(self._store_files(self._probe.files())))

    def _blob(self, value: Any) -> str:
        clean = self._redactor.json(value)
        return self.log.put(clean if isinstance(clean, str) else json.dumps(clean, default=str))

    def _note_request(self, data: HookInput) -> None:
        # Hooks run side by side, so whichever comes first writes the request down.
        if data["hook_event_name"] != "PreToolUse" or data["tool_use_id"] in self._asked:
            return
        self._asked.add(data["tool_use_id"])
        self._write(
            ToolRequested,
            agent=data.get("agent_id"),
            call_id=data["tool_use_id"],
            tool=data["tool_name"],
            input=data["tool_input"],
            version=self._version(),
            is_done=not self._probe.open_items() if self._probe else None,
        )

    def _note_decision(self, data: HookInput, answer: dict[str, Any]) -> None:
        event = data["hook_event_name"]
        if event == "PreToolUse":
            detail = answer.get("hookSpecificOutput") or {}
            ends_run = answer.get("continue_") is False
            if detail.get("permissionDecision") == "deny":
                self._refused(data, str(detail.get("permissionDecisionReason", "")), ends_run)
            elif answer.get("decision") == "block":  # the older way to say the same
                self._refused(data, str(answer.get("reason", "")), ends_run)
        elif event in ("Stop", "SubagentStop") and answer.get("decision") == "block":
            agent = cast(dict[str, Any], data).get("agent_id")
            self._write(StopRefused, agent=agent, reason=str(answer.get("reason", "")))

    def _refused(self, data: HookInput, reason: str, ends_run: bool) -> None:
        assert data["hook_event_name"] == "PreToolUse"
        self._settled.add(data["tool_use_id"])
        self._write(
            ToolRefused,
            agent=data.get("agent_id"),
            call_id=data["tool_use_id"],
            tool=data["tool_name"],
            reason=reason,
            ends_run=ends_run,
        )

    def see(self, message: Message) -> None:
        """Take from the message stream what no hook reports."""
        agent = self._agents.get(getattr(message, "parent_tool_use_id", None) or "")
        match message:
            case TaskStartedMessage(tool_use_id=str(call_id), task_id=agent_id):
                self._agents[call_id] = agent_id
            case SystemMessage(subtype="init"):
                self.session_id = message.data.get("session_id")
            case ResultMessage():
                self._result = message
                self.session_id = message.session_id
            case AssistantMessage():
                for block in message.content:
                    if isinstance(block, ToolUseBlock):
                        self._named[block.id] = block.name
                    elif isinstance(block, ThinkingBlock) and block.signature:
                        self._write(
                            Thinking, agent=agent, signature=block.signature, text=block.thinking
                        )
            case UserMessage(content=list(blocks)):
                results = [b for b in blocks if isinstance(b, ToolResultBlock)]
                self._note_results(agent, results)
                if results and message.parent_tool_use_id is None and message.uuid:
                    self._write(
                        Checkpoint,
                        session_id=self.session_id or "",
                        message_id=message.uuid,
                        after=tuple(block.tool_use_id for block in results),
                    )

    def _note_results(self, agent: str | None, results: Sequence[ToolResultBlock]) -> None:
        """A failed result that no hook told us about: the CLI turned the call down itself."""
        for block in results:
            if block.tool_use_id in self._settled or not block.is_error:
                continue
            self._settled.add(block.tool_use_id)
            self._write(
                ToolRejected,
                agent=agent,
                call_id=block.tool_use_id,
                tool=self._named.get(block.tool_use_id, "?"),
                reason=str(block.content),
            )


def _printable(value: Any) -> Any:
    """JSON can't carry half of a surrogate pair, and a model can produce one."""
    if isinstance(value, str):
        return value.encode("utf-8", "replace").decode("utf-8")
    if isinstance(value, dict):
        return {_printable(key): _printable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_printable(item) for item in value]
    return value

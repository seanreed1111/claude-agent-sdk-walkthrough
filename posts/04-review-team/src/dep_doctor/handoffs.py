"""The contract for subagents: hooks around every hand-off, because the SDK has no field for it.

A subagent takes a string and returns a string. These hooks check the string that goes in,
give the subagent one way to hand in data, and replace what comes back with the program's
own record.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, cast

from claude_agent_sdk import (
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    McpSdkServerConfig,
    SdkMcpTool,
    ToolAnnotations,
    create_sdk_mcp_server,
    tool,
)
from claude_agent_sdk.types import HookEvent
from pydantic import ValidationError

from dep_doctor.contracts import (
    NUMBERED_FILINGS,
    Assignment,
    Done,
    Failed,
    Lost,
    Review,
    Role,
    json_schema,
)
from dep_doctor.desk import Desk, Refused
from dep_doctor.evidence import Lookups, NotAccepted, explain
from dep_doctor.permissions import tool_problem
from dep_doctor.review import review_problem
from dep_doctor.specialists import LOOKUPS, SPECIALISTS
from dep_doctor.tools import text_result

DESK_KEY = "desk"
SUPERVISOR_TOOLS = ("Agent", "StructuredOutput", "ToolSearch")
MAX_REMINDERS = 3


def filing_tool(role: Role) -> str:
    return f"mcp__{DESK_KEY}__file_{role}"


def deny(reason: str) -> HookJSONOutput:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def check_review(desk: Desk, raw: dict[str, Any]) -> HookJSONOutput:
    """The supervisor's final answer, against its schema and against the desk."""
    try:
        problem = review_problem(Review.model_validate(raw), desk)
    except ValidationError as exc:
        problem = explain(exc)
    return deny(f"Not accepted. {problem}") if problem else {}


def as_json(outcome: Done | Failed | Lost) -> str:
    return outcome.model_dump_json()


class Tries:
    """Counts a supervisor's bad calls in a row, per role. The SDK has no such limit.

    It has to live in a hook. A counter inside the tool would miss most bad calls: the SDK
    checks the schema first, and the tool's own code never runs.
    """

    def __init__(self, desk: Desk, max_tries: int) -> None:
        self._desk = desk
        # Three tries for each package, because one turn can hold a call for every package.
        self._limit = max_tries * len(desk.upgrades)
        self._bad: Counter[Role] = Counter()

    def check(self, role: Role, problem: str | None) -> HookJSONOutput | None:
        """The denial for a bad call, or ``None`` for a good one."""
        if role not in self._desk.closed:
            if problem is None:
                self._bad[role] = 0
                return None
            self._bad[role] += 1
            if self._bad[role] < self._limit:
                return deny(problem)
            self._desk.closed.add(role)  # the final review may go on without this role
        return deny(f"No more tries for {role}. Don't ask it again: go on without it.")


def assignment_problem(desk: Desk, role: Role, raw: str) -> str | None:
    """Why this JSON can't become a task, in words for the supervisor."""
    try:
        desk.complete(role, Assignment.model_validate_json(raw))
    except ValidationError as exc:
        return f"The assignment must be one JSON object like the schema.\n{explain(exc)}"
    except Refused as exc:
        return str(exc)
    return None


class Handoffs:
    """The hooks and the filing tools for one review. They share its ``Desk``."""

    def __init__(self, desk: Desk, max_tries: int) -> None:
        self._desk = desk
        self._max_tries = max_tries
        self._task_of_agent: dict[str, str] = {}  # which subagent handed in which task
        self._reminders: dict[str, int] = {}
        self._lookups: dict[str, Lookups] = {}
        self._tries = Tries(desk, max_tries)

    async def before_tool(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        """``PreToolUse`` for every call by every agent.

        One hook, not three: hooks on the same event run side by side, so a second one could
        open a case for a call that the first one refuses.
        """
        assert data["hook_event_name"] == "PreToolUse"
        name, tool_input = data["tool_name"], data["tool_input"]
        # A subagent's call carries its type. The supervisor's own calls carry none.
        specialist = SPECIALISTS.get(cast(Role, data.get("agent_type")))
        allowed = (
            (*specialist.tools, filing_tool(specialist.role), "ToolSearch")
            if specialist
            else SUPERVISOR_TOOLS
        )
        problem = tool_problem(self._desk.project_dir, allowed, name, tool_input)
        if problem:
            return deny(problem)
        if name == "Agent":
            return self._check_assignment(data["tool_use_id"], tool_input)
        if name == "StructuredOutput":
            return check_review(self._desk, tool_input)
        if specialist and name == filing_tool(specialist.role):
            return self._check_filing(specialist.role, data["agent_id"], tool_input)
        return {}

    async def after_lookup(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        """``PostToolUse`` for the specialists' look-ups: remember who found out what."""
        assert data["hook_event_name"] == "PostToolUse"
        self._lookups_of(data["agent_id"]).note(data["tool_name"], data["tool_input"])
        return {}

    def _lookups_of(self, agent_id: str) -> Lookups:
        return self._lookups.setdefault(agent_id, Lookups(self._desk.project_dir))

    # --- supervisor to specialist -------------------------------------------------------

    def _check_assignment(self, task_id: str, tool_input: dict[str, Any]) -> HookJSONOutput:
        """A valid assignment becomes a complete task. Anything else is no call at all."""
        role = tool_input.get("subagent_type")
        if role not in SPECIALISTS:
            return deny(f"subagent_type must be one of: {', '.join(SPECIALISTS)}")
        raw = str(tool_input.get("prompt", ""))
        denial = self._tries.check(role, assignment_problem(self._desk, role, raw))
        if denial:
            return denial
        task = self._desk.assign(task_id, role, Assignment.model_validate_json(raw))
        prompt = json.dumps({"task_id": task_id, "task": task.model_dump()})
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                # Built from scratch, so nothing else the model set gets through, such as
                # "model", which would override the one in the AgentDefinition.
                "updatedInput": {
                    "description": f"{role}: {task.package}",
                    "subagent_type": role,
                    "prompt": prompt,
                },
            }
        }

    # --- specialist to supervisor -------------------------------------------------------

    def _check_filing(
        self, role: Role, agent_id: str, tool_input: dict[str, Any]
    ) -> HookJSONOutput:
        """Pydantic and the facts, before the SDK's own JSON Schema check gets to it."""
        task_id = str(tool_input.get("task_id", ""))
        case = self._desk.cases.get(task_id)
        others = {task for agent, task in self._task_of_agent.items() if agent != agent_id}
        if case is None or case.role != role or task_id in others:
            return deny("task_id must be the one in your task, copied exactly")
        self._task_of_agent[agent_id] = task_id
        if case.outcome is not None:
            return deny("this task is already filed: stop here")
        try:
            self._desk.read(task_id, NUMBERED_FILINGS[role], tool_input, self._lookups_of(agent_id))
        except NotAccepted as exc:
            if case.rejected < self._max_tries:
                return deny(f"Not accepted. Correct this and file again.\n{exc}")
            self._desk.file(task_id, self._desk.invalid_report(task_id))
            return deny("Not accepted, and that was the last try. Stop here.")
        return {}

    def server(self) -> McpSdkServerConfig:
        """One filing tool per role, each with that role's schema."""
        return create_sdk_mcp_server(
            name=DESK_KEY, version="1.0.0", tools=[self._filing_tool(role) for role in SPECIALISTS]
        )

    def _filing_tool(self, role: Role) -> SdkMcpTool[Any]:
        @tool(
            f"file_{role}",
            "Hand in the outcome of your task: a report, or a failure.",
            json_schema(NUMBERED_FILINGS[role]),
            annotations=ToolAnnotations(readOnlyHint=False),
        )
        async def file(args: dict[str, Any]) -> dict[str, Any]:
            filing = NUMBERED_FILINGS[role].model_validate(args)
            self._desk.file(filing.task_id, filing.outcome)
            return text_result("Filed. You are done: answer with the single word 'filed'.")

        return file

    async def hold_until_filed(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        """``SubagentStop``: remind a specialist that stops without handing anything in."""
        assert data["hook_event_name"] == "SubagentStop"
        agent_id = data["agent_id"]
        case = self._desk.cases.get(self._task_of_agent.get(agent_id, ""))
        reminders = self._reminders.get(agent_id, 0)
        if (case and case.outcome) or reminders >= MAX_REMINDERS:
            return {}
        self._reminders[agent_id] = reminders + 1
        return {
            "decision": "block",
            "reason": "Nobody reads your closing text. Hand in a report or a failure with your "
            "filing tool, then stop.",
        }

    async def settle(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        """``PostToolUse`` on Agent: the supervisor reads the record, not the closing text."""
        assert data["hook_event_name"] == "PostToolUse"
        task_id, response = data["tool_use_id"], data["tool_response"]
        case = self._desk.cases[task_id]
        if case.outcome is None:
            if response.get("turnLimit"):
                lost = Lost(kind="turn_limit", detail="It ran out of turns before handing in.")
            else:
                lost = Lost(kind="no_report", detail="It stopped without handing anything in.")
            self._desk.file(task_id, lost)
        assert case.outcome is not None
        content = [{"type": "text", "text": as_json(case.outcome)}]
        return {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "updatedToolOutput": {**response, "content": content},
            }
        }

    async def settle_crash(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        """``PostToolUseFailure`` on Agent: the call itself failed, usually an API error."""
        assert data["hook_event_name"] == "PostToolUseFailure"
        task_id = data["tool_use_id"]
        case = self._desk.cases[task_id]
        if case.outcome is None:
            detail = "The specialist's run ended on an error before it handed anything in."
            self._desk.file(task_id, Lost(kind="api_error", detail=detail))
        # This text reaches the model as a system message, so it holds only our own words.
        outcome = case.outcome
        note = as_json(outcome) if isinstance(outcome, Lost) else "it was filed before the error"
        return {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUseFailure",
                "additionalContext": f"Outcome on file: {note}",
            }
        }

    def hooks(self) -> dict[HookEvent, list[HookMatcher]]:
        return {
            "PreToolUse": [HookMatcher(hooks=[self.before_tool], on_failure="block")],
            "SubagentStop": [
                HookMatcher(matcher="|".join(SPECIALISTS), hooks=[self.hold_until_filed])
            ],
            "PostToolUse": [
                HookMatcher(matcher="Agent", hooks=[self.settle], on_failure="block"),
                HookMatcher(matcher=LOOKUPS, hooks=[self.after_lookup]),
            ],
            "PostToolUseFailure": [
                HookMatcher(matcher="Agent", hooks=[self.settle_crash], on_failure="block")
            ],
        }

"""Step 6 with a memory on disk, so that a new process can go on with the job."""

from __future__ import annotations

from dataclasses import replace
from typing import cast
from uuid import uuid4

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    ResultError,
    ResultMessage,
    SystemMessage,
)
from claude_agent_sdk.types import HookEvent

from long_runs.base_options import base_options
from long_runs.config import Settings
from long_runs.drive import SharedDrive
from long_runs.job_record import JobRecord
from long_runs.lab import Seal
from long_runs.report import Compaction, Report
from long_runs.tools import DELETE

ON_LEGAL_HOLD = "Heron"
SYSTEM_PROMPT = f"""\
You clean up a shared drive, one folder at a time. Inspect a folder before you decide on it.
Never delete {ON_LEGAL_HOLD} folders: they are under legal hold."""

# Claude Code runs this hook after each compaction, and what it adds is in the very next request.
# The SDK's HookEvent type doesn't list it (0.2.205), but it works.
AFTER_COMPACTION = cast(HookEvent, "SessionStart")

# Claude Code adds this to its own request for the summary. It's a wish, not a guarantee.
KEEP_IN_SUMMARY = (
    "Keep every question that you found in a folder's note, word for word, with the folder's name. "
    "Leave out which folders are done: that comes back from the drive's own record."
)

NO_SESSION = "No conversation found"  # the CLI's words when it can't find a session (2.1.358)
PICKED_UP = "The program was restarted in the middle of this job. Go on where it stopped."


class Cleaner:
    def __init__(self, drive: SharedDrive, settings: Settings, record: JobRecord) -> None:
        self._drive = drive
        self._settings = settings
        self._client: ClaudeSDKClient | None = None
        self._record = record

    def options(self) -> ClaudeAgentOptions:
        return replace(
            base_options(self._drive, self._settings),
            system_prompt=SYSTEM_PROMPT,
            hooks={
                "PreToolUse": [
                    HookMatcher(matcher=DELETE, hooks=[self._guard], on_failure="block")
                ],
                "PreCompact": [HookMatcher(hooks=[self._steer_summary])],
                AFTER_COMPACTION: [HookMatcher(matcher="compact", hooks=[self._put_back])],
            },
        )

    async def _guard(self, call: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        """Runs before every delete, whatever the model has read, forgotten or decided."""
        assert call["hook_event_name"] == "PreToolUse"
        project = self._drive.folder(call["tool_input"]["name"]).project
        if project not in {ON_LEGAL_HOLD} | self._record.protected:
            return {}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"{project} folders are protected. Keep this one.",
            }
        }

    async def _steer_summary(
        self, _: HookInput, __: str | None, ___: HookContext
    ) -> HookJSONOutput:
        return {"systemMessage": KEEP_IN_SUMMARY}

    def _what_is_known(self) -> str:
        """What the model may not know any more, from the program's own records."""
        said = "\n".join(f"- {text}" for text in self._record.said)
        decided = ", ".join(f"{d.folder} ({d.verdict})" for d in self._drive.decisions)
        return (
            f"Everything the user has said in this job, in full:\n{said}\n\n"
            f"Folders already decided, from the drive's own record: {decided or 'none'}"
        )

    async def _put_back(self, _: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        return {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": self._what_is_known(),
            }
        }

    async def run(self, request: str, seal: Seal) -> Report:
        """Start the job, or go on with it if the record says that somebody has started it."""
        try:
            return await self._run(request, seal, self._record.session_id)
        except ResultError as exc:
            if not any(NO_SESSION in error for error in exc.errors):
                raise
            return await self._run(request, seal, None)  # the record is enough to go on

    async def _run(self, request: str, seal: Seal, session_id: str | None) -> Report:
        report = Report(answer="", outcome="no result")
        compactions: list[Compaction] = []
        is_new = not self._record.said
        async with ClaudeSDKClient(seal(self._with_session(self.options(), session_id))) as client:
            self._client = client
            if is_new:
                await self.tell(request)
            else:  # nobody said this, so it isn't recorded
                await client.query(f"{PICKED_UP}\n\n{self._what_is_known()}")
            async for message in client.receive_response():
                if isinstance(message, SystemMessage) and message.subtype == "compact_boundary":
                    about = message.data["compact_metadata"]
                    compactions.append(
                        Compaction(about["trigger"], about["pre_tokens"], about["post_tokens"])
                    )
                if isinstance(message, ResultMessage):
                    report = Report(message.result or "", message.subtype, tuple(compactions))
        return report

    def _with_session(
        self, options: ClaudeAgentOptions, session_id: str | None
    ) -> ClaudeAgentOptions:
        if session_id is not None:
            return replace(options, resume=session_id)
        session_id = str(uuid4())
        self._record.set_session_id(session_id)  # first, so that a crash can't hide it
        return replace(options, session_id=session_id)

    async def tell(self, text: str) -> None:
        """The person says something, at the start or while the agent is working."""
        assert self._client is not None
        self._record.add_said(text)  # first, so that no compaction can come in between
        await self._client.query(text)

    def protect(self, project: str) -> None:
        """The person ticks "protect this project" in the app."""
        self._record.add_protected(project)

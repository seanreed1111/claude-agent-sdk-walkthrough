"""Step 6, the finished agent: what must never happen is refused in code."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    ResultMessage,
    SystemMessage,
)
from claude_agent_sdk.types import HookEvent

from long_runs.base_options import base_options
from long_runs.config import Settings
from long_runs.drive import SharedDrive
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


class Cleaner:
    def __init__(self, drive: SharedDrive, settings: Settings) -> None:
        self._drive = drive
        self._settings = settings
        self._client: ClaudeSDKClient | None = None
        self._said: list[str] = []
        self._protected = {ON_LEGAL_HOLD}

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
        if project not in self._protected:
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

    async def _put_back(self, _: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        """What the summary may have lost, from the program's own record."""
        said = "\n".join(f"- {text}" for text in self._said)
        decided = ", ".join(f"{d.folder} ({d.verdict})" for d in self._drive.decisions)
        return {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": (
                    f"Everything the user has said in this job, in full:\n{said}\n\n"
                    f"Folders already decided, from the drive's own record: {decided or 'none'}"
                ),
            }
        }

    async def run(self, request: str, seal: Seal) -> Report:
        """Do one job. ``seal`` is how the lab keeps the run away from your key and the real API."""
        report = Report(answer="", outcome="no result")
        compactions: list[Compaction] = []
        async with ClaudeSDKClient(seal(self.options())) as client:
            self._client = client
            await self.tell(request)
            async for message in client.receive_response():
                if isinstance(message, SystemMessage) and message.subtype == "compact_boundary":
                    about = message.data["compact_metadata"]
                    compactions.append(
                        Compaction(about["trigger"], about["pre_tokens"], about["post_tokens"])
                    )
                if isinstance(message, ResultMessage):
                    report = Report(message.result or "", message.subtype, tuple(compactions))
        return report

    async def tell(self, text: str) -> None:
        """The person says something, at the start or while the agent is working."""
        assert self._client is not None
        self._said.append(text)  # first, so that no compaction can come in between
        await self._client.query(text)

    def protect(self, project: str) -> None:
        """The person ticks "protect this project" in the app."""
        self._protected.add(project)

"""The same agent, when there is more to put back than a hook can add.

Three changes: each kind of knowledge has a hook of its own, the folders that are done stay out
of the text, and if the words can't be put back, nothing is deleted any more.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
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
from long_runs.tools import DELETE, drive_server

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

PROMPT_LIMIT = 50_000  # a choice of ours. A prompt has no such limit of its own
HOOK_LIMIT = 10_000  # characters that one hook can add (0.2.205). Of more, 2,000 arrive
LONG = 1_000

NO_SESSION = "No conversation found"  # the CLI's words when it can't find a session (2.1.358)
# Claude Code saves the conversation slightly later than it works. So after a crash the last steps
# can be missing from it, and a list of folders in it can be out of date.
PICKED_UP = (
    "The program was restarted in the middle of this job. Go on where it stopped. The last steps "
    "may be missing from this conversation, so call list_folders first, to see what is left."
)


class TooMuchToPutBack(Exception):
    """What the user has said doesn't fit, not even with the long messages cut."""


def length(text: str) -> int:
    """How long a text is for Claude Code. It counts like JavaScript, where most emoji are two."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def words(said: Sequence[str], limit: int) -> str:
    """What the user has said, in full if it fits. If not, long messages lose their end. The
    request and the short messages stay whole, because that's where the rules usually are."""

    def text(messages: Iterable[str]) -> str:
        return "Everything the user has said in this job:\n" + "\n".join(f"- {m}" for m in messages)

    if length(text(said)) <= limit:
        return text(said)
    cut = text(
        message
        if i == 0 or len(message) <= LONG
        else f"{message[:LONG]} [cut here, {len(message):,} characters in all]"
        for i, message in enumerate(said)
    )
    if length(cut) > limit:
        raise TooMuchToPutBack(f"{length(cut):,} characters, and {limit:,} fit")
    return cut


class Cleaner:
    def __init__(self, drive: SharedDrive, settings: Settings, record: JobRecord) -> None:
        self._drive = drive
        self._settings = settings
        self._client: ClaudeSDKClient | None = None
        self._record = record
        self._knows_the_words = True
        self._kept_in_doubt: list[str] = []

    def options(self) -> ClaudeAgentOptions:
        return replace(
            base_options(self._drive, self._settings),
            system_prompt=SYSTEM_PROMPT,
            mcp_servers={"drive": drive_server(self._drive, lists_undecided=True)},
            hooks={
                "PreToolUse": [
                    HookMatcher(matcher=DELETE, hooks=[self._guard], on_failure="block")
                ],
                "PreCompact": [HookMatcher(hooks=[self._steer_summary])],
                AFTER_COMPACTION: [
                    HookMatcher(
                        matcher="compact", hooks=[self._put_back_words, self._put_back_progress]
                    )
                ],
            },
        )

    async def _guard(self, call: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        """Runs before every delete, whatever the model has read, forgotten or decided."""
        assert call["hook_event_name"] == "PreToolUse"
        name = call["tool_input"]["name"]
        if not self._knows_the_words:
            self._kept_in_doubt.append(name)
            return self._refuse("The user's words may be missing since the summary. Keep it.")
        project = self._drive.folder(name).project
        if project not in {ON_LEGAL_HOLD} | self._record.protected:
            return {}
        return self._refuse(f"{project} folders are protected. Keep this one.")

    def _refuse(self, reason: str) -> HookJSONOutput:
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }

    async def _steer_summary(
        self, _: HookInput, __: str | None, ___: HookContext
    ) -> HookJSONOutput:
        self._knows_the_words = False  # until the hook below has put them back
        return {"systemMessage": KEEP_IN_SUMMARY}

    def _progress(self) -> str:
        """A number, however many folders there are. The names are one tool call away."""
        done = len(self._drive.decisions)
        return f"Progress: {done} folders have a decision. list_folders shows only the others."

    async def _put_back_words(
        self, _: HookInput, __: str | None, ___: HookContext
    ) -> HookJSONOutput:
        text = words(self._record.said, HOOK_LIMIT)
        self._knows_the_words = True  # not reached if anything above raises
        return self._add(text)

    async def _put_back_progress(
        self, _: HookInput, __: str | None, ___: HookContext
    ) -> HookJSONOutput:
        return self._add(self._progress())

    def _add(self, text: str) -> HookJSONOutput:
        return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}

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
            else:
                everything = words(self._record.said, PROMPT_LIMIT)
                # Nobody said this, so it isn't recorded.
                await client.query(f"{PICKED_UP}\n\n{everything}\n\n{self._progress()}")
            async for message in client.receive_response():
                if isinstance(message, SystemMessage) and message.subtype == "compact_boundary":
                    about = message.data["compact_metadata"]
                    compactions.append(
                        Compaction(about["trigger"], about["pre_tokens"], about["post_tokens"])
                    )
                if isinstance(message, ResultMessage):
                    report = Report(
                        message.result or "",
                        message.subtype,
                        tuple(compactions),
                        tuple(self._kept_in_doubt),
                    )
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

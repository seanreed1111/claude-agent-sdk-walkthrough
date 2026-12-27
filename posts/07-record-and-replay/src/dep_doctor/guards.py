"""The guards: one place that every tool call, every finish and every stop has to pass.

Each guard answers a failure mode with a question to the ``Job``. They can be switched off
one by one, so you can watch the failure happen and then watch it being stopped.
"""

from __future__ import annotations

import json
from collections import Counter
from enum import StrEnum
from typing import Any

from claude_agent_sdk import HookContext, HookInput, HookJSONOutput, HookMatcher
from claude_agent_sdk.types import HookEvent
from pydantic import ValidationError

from dep_doctor.brief import PINS, change_problem, change_verdict
from dep_doctor.contracts import Report, Verdict, explain
from dep_doctor.job import Job, report_problem
from dep_doctor.tools import ASK_OWNER, FILE_VERDICT, RUN_TESTS, one_line

REVIEWER = "reviewer"
AGENT_TOOLS = ("Read", "Edit", RUN_TESTS, ASK_OWNER, "Agent", "StructuredOutput")
REVIEWER_TOOLS = ("Read", FILE_VERDICT)


class Guard(StrEnum):
    BRIEF = "brief"  # changes the request doesn't cover
    RECORD = "record"  # reports that the facts don't support
    REPEATS = "repeats"  # the same step again, with nothing changed since
    FINISH = "finish"  # stopping too early, or not stopping
    ASK = "ask"  # assuming an answer instead of asking
    REVIEW = "review"  # work that nobody else looked at


ALL_GUARDS = frozenset(Guard)


def deny(reason: str) -> HookJSONOutput:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


class Guards:
    """The hooks for one job."""

    def __init__(
        self,
        job: Job,
        active: frozenset[Guard],
        max_tries: int,
        *,
        is_observing: bool = False,
    ) -> None:
        self._job = job
        # Observing: a guard only writes down what it would have refused. The limits on tools
        # and files are no guards, and hold in any case.
        self._is_observing = is_observing
        self._call_id = ""
        self._active = active
        self._max_tries = max_tries
        self._calls: Counter[tuple[object, ...]] = Counter()
        self._refused_repeats = 0
        self._reminders = 0
        self._has_report = False
        self._is_review_open = False
        self.review_state: str | None = None  # the version the newest review is about
        self._opened_by_reviewer: set[str] = set()

    # --- before a tool runs -------------------------------------------------------------

    async def before_tool(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        assert data["hook_event_name"] == "PreToolUse"
        name, tool_input = data["tool_name"], data["tool_input"]
        self._call_id = tool_use_id or ""  # nothing below waits, so this can't mix up
        is_reviewer = data.get("agent_type") == REVIEWER
        if name not in (REVIEWER_TOOLS if is_reviewer else AGENT_TOOLS):
            return self._refuse(name, f"{name} is not one of your tools")
        if name in ("Read", "Edit") and self._name_of(tool_input) is None:
            return self._refuse(name, "that is not one of this project's files")
        if name == FILE_VERDICT:
            return self._check_verdict(tool_input)
        if name == "StructuredOutput":
            return self._check_report(tool_input)
        if is_reviewer:
            return {}
        if Guard.FINISH in self._active and not self._job.open_items():
            text = "Everything asked for is done and checked. Report finished."
            if refusal := self._guard(name, text):
                return refusal
        if Guard.REPEATS in self._active and (stop := self._check_repeat(name, tool_input)):
            return stop
        if name == "Edit":
            return self._check_edit(tool_input)
        if name == "Agent":
            return self._open_review()
        return {}

    def _refuse(self, name: str, reason: str) -> HookJSONOutput:
        self._job.say(f"refused {name.rpartition('__')[2]}: {one_line(reason)}")
        return deny(reason)

    def _guard(self, name: str, reason: str) -> HookJSONOutput | None:
        """Refuse, or only write it down when observing."""
        if not self._is_observing:
            return self._refuse(name, reason)
        self._job.fact("would_refuse", call_id=self._call_id, tool=name, reason=reason)
        return None

    def _name_of(self, tool_input: dict[str, Any]) -> str | None:
        return self._job.workspace.name_of(str(tool_input.get("file_path", "")))

    def _check_repeat(self, name: str, tool_input: dict[str, Any]) -> HookJSONOutput | None:
        """The same call gives the same answer, as long as nothing else has changed."""
        job, call = self._job, json.dumps(tool_input, sort_keys=True)
        situation = (job.workspace.state(), job.brief.may_edit_code, not job.before_review())
        key = (name, call, situation)
        self._calls[key] += 1
        if self._calls[key] <= 2:  # twice is fine: the first answer may be far back by now
            return None
        self._refused_repeats += 1
        if self._refused_repeats >= self._max_tries:
            if self._is_observing:
                self._guard(name, "the agent keeps repeating itself")
                return None
            self._job.say("stopped: the agent keeps repeating itself")
            # "continue" ends the run, but this one call would still go ahead without the denial.
            return {
                "continue_": False,
                "stopReason": "the agent keeps repeating itself",
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": "Stop here.",
                },
            }
        return self._guard(
            name,
            "You made this exact call twice, and nothing has changed since. The answer would be "
            "the same. Use it, try something else, or report blocked.",
        )

    def _check_edit(self, tool_input: dict[str, Any]) -> HookJSONOutput:
        """Work out what the file would say, and judge that instead of the call."""
        name = self._name_of(tool_input)
        assert name is not None
        workspace, files = self._job.workspace, self._job.workspace.files()
        old, new = str(tool_input.get("old_string", "")), str(tool_input.get("new_string", ""))
        before = files[name].decode("utf-8", errors="replace")
        if "\r\n" in before and "\r\n" not in old:  # the CLI shows and accepts plain \n
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        count = before.count(old) if old else 0
        if count == 0:
            return self._refuse("Edit", f"old_string must match text in {name} exactly")
        if count > 1 and not tool_input.get("replace_all"):
            return self._refuse("Edit", "old_string matches more than once")
        after = before.replace(old, new)
        start = workspace.start[name].decode("utf-8", errors="replace")
        problem = change_problem(self._job.brief, name, start, after)
        verdict = change_verdict(self._job.brief, name, start, after)
        if verdict == "covered" and name != PINS and self._job.is_decision_assumed:
            verdict, reason = "undecided", "nobody was asked, and silence was taken as a yes"
            self._job.fact(
                "change_judged", call_id=self._call_id, file=name, verdict=verdict, reason=reason
            )
        if problem:
            self._job.fact(
                "change_judged", call_id=self._call_id, file=name, verdict=verdict, reason=problem
            )
        if problem and Guard.BRIEF in self._active:
            return self._guard("Edit", problem) or {}
        return {}

    def _check_report(self, tool_input: dict[str, Any]) -> HookJSONOutput:
        try:
            report = Report.model_validate(tool_input)
        except ValidationError as exc:
            return self._refuse("report", explain(exc))
        problem = report_problem(self._job, report) if Guard.RECORD in self._active else None
        if problem and (refusal := self._guard("report", problem)):
            return refusal
        self._has_report = True
        return {}

    # --- the reviewer ---------------------------------------------------------------------

    def _open_review(self) -> HookJSONOutput:
        """Replace whatever the agent wrote about its own work with the facts."""
        job, state = self._job, self._job.workspace.state()
        if items := job.before_review():
            return self._refuse("Agent", "Not ready for review:\n- " + "\n- ".join(items))
        if self._is_review_open:  # two calls in one turn would run side by side
            return self._refuse("Agent", "One review at a time.")
        if state in job.reviews:
            text = "This version was reviewed already. Change it first."
            if refusal := self._guard("Agent", text):
                return refusal
        if self._job.reviews_opened >= self._max_tries:
            return self._refuse("Agent", "No more reviews. Hand in your report as blocked.")
        self._job.reviews_opened += 1
        self._is_review_open = True
        self.review_state = state
        self._opened_by_reviewer = set()
        task = {
            "request": [goal.model_dump() for goal in job.brief.goals],
            "changed_files": list(job.workspace.changed()),
            "diff": job.workspace.diff(),
        }
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "updatedInput": {
                    "description": "review the change",
                    "subagent_type": REVIEWER,
                    "prompt": json.dumps(task),
                },
            }
        }

    def _check_verdict(self, tool_input: dict[str, Any]) -> HookJSONOutput:
        """A verdict counts only from a reviewer that opened what it judges."""
        try:
            Verdict.model_validate(tool_input)
        except ValidationError as exc:
            return self._refuse("verdict", explain(exc))
        unopened = self._job.workspace.changed().keys() - self._opened_by_reviewer
        if unopened:
            names = ", ".join(sorted(unopened))
            return self._guard("verdict", f"Read these files first: {names}") or {}
        return {}

    async def after_read(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        """``PostToolUse`` runs only for calls that worked, so this is what was really opened."""
        assert data["hook_event_name"] == "PostToolUse"
        name = self._name_of(data["tool_input"])
        if data.get("agent_type") == REVIEWER and name is not None:
            self._opened_by_reviewer.add(name)
        return {}

    async def after_review(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        """The agent reads the verdict on record, not the reviewer's closing words."""
        assert data["hook_event_name"] == "PostToolUse"
        self._is_review_open = False
        verdict = self._job.reviews.get(self.review_state or "")
        text = verdict.model_dump_json() if verdict else "The reviewer gave no verdict."
        output = {**data["tool_response"], "content": [{"type": "text", "text": text}]}
        return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": output}}

    async def after_failed_review(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        """The review itself broke off, for example on an API error. It may be tried again."""
        self._is_review_open = False
        return {}

    # --- stopping -------------------------------------------------------------------------

    async def before_stop(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        """The agent wants to end in plain text, without handing in a report."""
        if self._has_report or Guard.FINISH not in self._active:
            return {}
        if self._reminders >= self._max_tries:  # our own limit, before the CLI's
            return {}
        self._reminders += 1
        items = self._job.open_items() or ["hand in the report"]
        if self._is_observing:
            self._job.fact("would_send_back", open_items=items)
            return {}
        self._job.say(f"sent back: {len(items)} item(s) still open")
        return {
            "decision": "block",
            "reason": "You stopped without a report. Still open:\n- " + "\n- ".join(items),
        }

    def hooks(self) -> dict[HookEvent, list[HookMatcher]]:
        return {
            # If this hook itself fails, the call is refused instead of let through.
            "PreToolUse": [HookMatcher(hooks=[self.before_tool], on_failure="block")],
            "PostToolUse": [
                HookMatcher(matcher="Read", hooks=[self.after_read]),
                HookMatcher(matcher="Agent", hooks=[self.after_review], on_failure="block"),
            ],
            "PostToolUseFailure": [HookMatcher(matcher="Agent", hooks=[self.after_failed_review])],
            "Stop": [HookMatcher(hooks=[self.before_stop])],
        }

"""Rules that recognise a known failure in a list of events.

A rule is a plain function from events to findings. The same rules run after every event of a
live run and over a stored one, so a rule written today also searches last month's runs.

These need no knowledge of the job. Rules that do belong to the program that knows it.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence

from runlog.events import AnyEvent, Finding, RunEnded, ToolFinished, ToolRequested

Rule = Callable[[Sequence[AnyEvent]], Iterator[Finding]]
REPEATS_ALLOWED = 2


def find(events: Sequence[AnyEvent], rules: Sequence[Rule]) -> list[Finding]:
    """What the rules see and the events don't say yet. Each code is reported once per run."""
    known = {event.code for event in events if isinstance(event, Finding)}
    new: dict[str, Finding] = {}
    for rule in rules:
        for finding in rule(events):
            if finding.code not in known:
                new.setdefault(finding.code, finding)
    return list(new.values())


def finding(code: str, mast: str | None, message: str, *evidence: AnyEvent) -> Finding:
    last = evidence[-1]
    seqs = tuple(event.seq for event in evidence)
    return Finding(
        at=last.at, agent=last.agent, code=code, mast=mast, message=message, evidence=seqs
    )


def finished_calls(events: Sequence[AnyEvent]) -> Iterator[tuple[ToolRequested, ToolFinished]]:
    """Calls that really ran. A refused call did no harm, so no rule here counts it."""
    asked = {e.call_id: e for e in events if isinstance(e, ToolRequested)}
    for event in events:
        if isinstance(event, ToolFinished) and event.call_id in asked:
            yield asked[event.call_id], event


def repeated_call(events: Sequence[AnyEvent]) -> Iterator[Finding]:
    """The same call on the same files gives the same answer."""
    seen: defaultdict[tuple[object, ...], list[AnyEvent]] = defaultdict(list)
    for asked, done in finished_calls(events):
        key = (asked.agent, asked.tool, json.dumps(asked.input, sort_keys=True), asked.version)
        seen[key].append(done)
        if len(seen[key]) == REPEATS_ALLOWED + 1:
            text = f"{asked.tool} ran {len(seen[key])} times with the same input"
            text += " on the same files" if asked.version else ""
            yield finding("REPEATED_CALL", "FM-1.3", text, *seen[key])


def work_after_done(events: Sequence[AnyEvent]) -> Iterator[Finding]:
    """Nothing was open any more, and the files changed again."""
    for asked, done in finished_calls(events):
        if asked.is_done and done.version != asked.version:
            text = f"{asked.tool} changed the files when nothing was left to do"
            yield finding("WORK_AFTER_DONE", "FM-1.5", text, asked, done)


def no_report(events: Sequence[AnyEvent]) -> Iterator[Finding]:
    """The run counts as a success, and there's no result in it."""
    for event in events:
        if isinstance(event, RunEnded) and not event.is_error and event.report is None:
            yield finding("NO_REPORT", "FM-3.1", "the agent stopped without a report", event)


def run_failed(events: Sequence[AnyEvent]) -> Iterator[Finding]:
    """The failures that the SDK reports by itself."""
    for event in events:
        if not isinstance(event, RunEnded) or not event.is_error:
            continue
        code = LIMITS.get(event.subtype, "RUN_CRASHED")
        if event.api_status is not None:
            is_busy = event.api_status in (408, 409, 429) or event.api_status >= 500
            code = "API_BUSY" if is_busy else "API_REFUSED"
        status = f" (HTTP {event.api_status})" if event.api_status is not None else ""
        yield finding(code, None, f"the run ended early: {event.subtype}{status}", event)


LIMITS = {
    "error_max_turns": "TURN_LIMIT",
    "error_max_budget_usd": "BUDGET_SPENT",
    "error_max_structured_output_retries": "NO_VALID_REPORT",
}
GENERIC_RULES: tuple[Rule, ...] = (repeated_call, work_after_done, no_report, run_failed)

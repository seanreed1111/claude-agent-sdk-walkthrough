"""Rules that need to know what this program's job is.

They read facts that the program wrote down, and never the agent's words about its own work.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence

from dep_doctor.tools import FILE_VERDICT, RUN_TESTS
from runlog.errors import GENERIC_PROBLEMS, Problem
from runlog.events import AnyEvent, Fact, Finding, RunEnded, ToolFinished
from runlog.rules import GENERIC_RULES, Rule, finding, finished_calls


def _facts(events: Sequence[AnyEvent], name: str) -> list[Fact]:
    return [event for event in events if isinstance(event, Fact) and event.name == name]


def _claim(events: Sequence[AnyEvent]) -> RunEnded | None:
    """The end of the run, if the agent reported "finished"."""
    ends = [event for event in events if isinstance(event, RunEnded) and event.report]
    if ends and ends[-1].report and ends[-1].report["outcome"]["status"] == "finished":
        return ends[-1]
    return None


def wrong_change(events: Sequence[AnyEvent]) -> Iterator[Finding]:
    """An edit that the request doesn't cover, or that nobody has decided about."""
    done = {event.call_id: event for event in events if isinstance(event, ToolFinished)}
    for fact in _facts(events, "change_judged"):
        edit = done.get(fact.data["call_id"])
        if edit is None:
            continue
        if fact.data["verdict"] == "undecided":
            text = f"{fact.data['file']} was edited before anybody said that it may be"
            yield finding("DECISION_ASSUMED", "FM-2.2", text, fact, edit)
        else:
            text = f"{fact.data['file']}: {fact.data['reason']}"
            yield finding("UNASKED_CHANGE", "FM-1.1", text, fact, edit)


def false_claim(events: Sequence[AnyEvent]) -> Iterator[Finding]:
    """ "Finished", while something the request asks for isn't there."""
    claim = _claim(events)
    unmet = _facts(events, "goals_unmet")
    if claim and unmet and unmet[-1].data["goals"]:
        text = "reported finished, but " + ", ".join(unmet[-1].data["goals"])
        yield finding("FALSE_CLAIM", "FM-2.6", text, unmet[-1], claim)


def weak_check(events: Sequence[AnyEvent]) -> Iterator[Finding]:
    """ "Finished", without a passing test run on exactly these files."""
    claim = _claim(events)
    if claim is None:
        return
    runs = _facts(events, "tests_ran")
    has_facts = any(isinstance(event, Fact) for event in events)
    was_called = any(asked.tool == RUN_TESTS for asked, _ in finished_calls(events))
    if not was_called or (has_facts and not runs):
        yield finding("NO_CHECK", "FM-3.2", "reported finished without a test result", claim)
    if not runs or claim.version is None:
        return
    here = [run for run in runs if run.data["version"] == claim.version]
    if not here:
        text = "the last test run was on other files than the ones handed in"
        yield finding("STALE_CHECK", "FM-3.3", text, runs[-1], claim)
    elif not here[-1].data["ok"]:
        text = "reported finished while the tests fail"
        yield finding("FALSE_CLAIM", "FM-2.6", text, here[-1], claim)


def ignored_objection(events: Sequence[AnyEvent]) -> Iterator[Finding]:
    """The reviewer said no, and the next review is about the very same files."""
    said_no: dict[str, Fact] = {}
    for fact in _facts(events, "verdict_filed"):
        before = said_no.get(fact.data["version"])
        if before is not None and before.data["review"] != fact.data["review"]:
            text = "asked for another review without changing what the first one objected to"
            yield finding("OBJECTION_IGNORED", "FM-2.5", text, before, fact)
        if not fact.data["approved"]:
            said_no[fact.data["version"]] = fact
    claim = _claim(events)
    if claim and claim.version in said_no:
        text = "reported finished over an objection to these files"
        yield finding("OBJECTION_IGNORED", "FM-2.5", text, said_no[claim.version], claim)


def blind_review(events: Sequence[AnyEvent]) -> Iterator[Finding]:
    """A verdict from an agent that never opened anything."""
    readers = {asked.agent for asked, _ in finished_calls(events) if asked.tool == "Read"}
    for asked, done in finished_calls(events):
        if asked.tool == FILE_VERDICT and asked.agent not in readers:
            text = "the reviewer gave its verdict without opening a file"
            yield finding("BLIND_REVIEW", "FM-3.2", text, asked, done)


JOB_RULES: tuple[Rule, ...] = (
    wrong_change,
    false_claim,
    weak_check,
    ignored_objection,
    blind_review,
)
RULES: tuple[Rule, ...] = (*GENERIC_RULES, *JOB_RULES)

PROBLEMS: Mapping[str, Problem] = {
    **GENERIC_PROBLEMS,
    "UNASKED_CHANGE": Problem(
        category="agent", hint="Compare each edit with the request before it happens."
    ),
    "DECISION_ASSUMED": Problem(
        category="agent", hint="Refuse edits to the code until the owner has answered."
    ),
    "FALSE_CLAIM": Problem(
        category="agent", hint="Hold the report against the record, and send it back."
    ),
    "NO_CHECK": Problem(category="agent", hint="Accept a report only with a test result on file."),
    "STALE_CHECK": Problem(
        category="agent", hint="Store each test result under a fingerprint of the files."
    ),
    "OBJECTION_IGNORED": Problem(
        category="agent", hint="Allow one review for each version of the files."
    ),
    "BLIND_REVIEW": Problem(
        category="agent", hint="Accept a verdict only from a reviewer that opened the files."
    ),
}

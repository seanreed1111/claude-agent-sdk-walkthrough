"""Takes knowledge out of a record, to see which failures the rest still shows."""

from __future__ import annotations

from collections.abc import Sequence
from enum import IntEnum

from runlog.events import AnyEvent, Fact, Finding, RunEnded, ToolFinished, ToolRequested


class Level(IntEnum):
    CALLS = 1  # what the SDK reports by itself: calls, results, the final report
    VERSIONS = 2  # and which version of the files each step saw
    RESULTS = 3  # and test results, verdicts and answers as data
    REQUEST = 4  # and the request as data: what is unmet, unasked or undecided


RESULTS = {"tests_ran", "verdict_filed", "owner_answered"}


def cut(events: Sequence[AnyEvent], level: Level) -> list[AnyEvent]:
    kept: list[AnyEvent] = []
    for event in events:
        if isinstance(event, Finding):
            continue
        needed = Level.RESULTS if getattr(event, "name", "") in RESULTS else Level.REQUEST
        if isinstance(event, Fact) and level < needed:
            continue
        if isinstance(event, ToolRequested) and level < Level.REQUEST:
            event = event.model_copy(update={"is_done": None})
        if isinstance(event, ToolRequested | ToolFinished | RunEnded) and level < Level.VERSIONS:
            event = event.model_copy(update={"version": None})
        kept.append(event)
    return kept

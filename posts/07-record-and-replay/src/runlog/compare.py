"""Did two runs do the same? Compares call by call, because parallel calls have no fixed order."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from runlog.events import (
    AnyEvent,
    Fact,
    RunEnded,
    RunStarted,
    StopRefused,
    ToolFailed,
    ToolFinished,
    ToolRefused,
    ToolRejected,
    ToolRequested,
)
from runlog.wire import swap_text

END = "the end"
Outcome = ToolFinished | ToolFailed | ToolRefused | ToolRejected


def _steps(events: Sequence[AnyEvent]) -> dict[str, str]:
    """Each thing that happened, under a name that is the same in both runs."""
    started = next(e for e in events if isinstance(e, RunStarted))
    steps: dict[str, str] = {}

    def note(name: str, *what: Any) -> None:
        steps[name] = json.dumps(swap_text(list(what), started.folder, "<work>"), sort_keys=True)

    count: dict[str, int] = {}
    ending = 0
    for event in events:
        if isinstance(event, ToolRequested):
            note(f"call {event.call_id} ({event.tool})", event.input)
        elif isinstance(event, Outcome):
            detail = getattr(event, "reason", None) or getattr(event, "error", None)
            version = getattr(event, "version", None)
            note(f"result of {event.call_id} ({event.tool})", event.kind, detail, version)
        elif isinstance(event, Fact) and not event.name.startswith("would_"):
            # What a guard would have done depends on the mode, not on what happened.
            count[event.name] = count.get(event.name, 0) + 1
            note(f"fact {event.name} #{count[event.name]}", event.data)
        elif isinstance(event, StopRefused):
            ending += 1
            note(f"sent back #{ending}", event.reason)
        elif isinstance(event, RunEnded):
            note(
                END,
                event.subtype,
                event.is_error,
                event.report,
                event.is_delivered,
                event.open_items,
                event.version,
            )
    return steps


def first_difference(old: Sequence[AnyEvent], new: Sequence[AnyEvent]) -> str | None:
    """The most telling difference: a step that went differently, a new one, or a missing one.

    How the runs ended comes last, because it usually only follows from the rest.
    """
    before, after = _steps(old), _steps(new)
    end = (before.pop(END, None), after.pop(END, None))
    for name, what in before.items():
        if name in after and after[name] != what:
            return f"{name}: was {what[:300]}, is {after[name][:300]}"
    for name, what in after.items():
        if name not in before:
            return f"{name}: new, {what[:300]}"
    for name in before:
        if name not in after:
            return f"{name}: missing now"
    return None if end[0] == end[1] else f"{END}: was {end[0]}, is {end[1]}"

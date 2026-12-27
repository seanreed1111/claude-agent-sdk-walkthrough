"""A finished run as a few lines a person can read."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence

from runlog.events import (
    AgentStarted,
    AgentStopped,
    AnyEvent,
    Checkpoint,
    Fact,
    Finding,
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


def _short(value: object, limit: int = 120) -> str:
    text = value if isinstance(value, str) else json.dumps(value)
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _line(event: AnyEvent, folder: str) -> str | None:
    match event:
        case RunStarted():
            return f"run {event.run_id} ({event.purpose}) on files {event.version}"
        case ToolRequested():
            return f"{event.tool} {_short(event.input).replace(folder + '/', '')}"
        case ToolRefused():
            return f"  refused: {_short(event.reason)}{' (ends the run)' * event.ends_run}"
        case ToolRejected():
            return f"{event.tool}: turned down by the CLI: {_short(event.reason)}"
        case ToolFinished():
            return f"  {event.tool} is done"
        case ToolFailed():
            return f"  {event.tool} failed: {_short(event.error)}"
        case AgentStarted():
            return f"agent {event.name} starts"
        case AgentStopped():
            return f"agent {event.name} ends"
        case Checkpoint():
            return None  # after every step, so it would only be noise here
        case StopRefused():
            return f"wanted to stop, sent back: {_short(event.reason)}"
        case Thinking():
            return f"thinking: {_short(event.text)}" if event.text else None
        case Fact():
            return f"= {event.name} {_short(event.data)}"
        case Finding():
            steps = ", ".join(map(str, event.evidence))
            mast = f" ({event.mast})" if event.mast else ""
            return f"!! {event.code}{mast}: {event.message} [from {steps}]"
        case RunEnded():
            report = _short(event.report) if event.report else "no report"
            end = "delivered" if event.is_delivered else "nothing delivered"
            return f"end: {event.subtype}, {report}, {end}"


def timeline(events: Sequence[AnyEvent]) -> Iterator[str]:
    """One line per step. A finished call gets one if it changed files or a finding rests on it."""
    folder = next((e.folder for e in events if isinstance(e, RunStarted)), "\0")
    cited = {seq for e in events if isinstance(e, Finding) for seq in e.evidence}
    version = ""
    for event in events:
        line = _line(event, folder)
        now = getattr(event, "version", None) or version
        if version and now != version:
            line = f"{line}. Files are now {now}"
        elif isinstance(event, ToolFinished) and event.seq not in cited:
            line = None
        version = now
        if line is not None:
            indent = "    " if event.agent else ""
            yield f"{event.seq:>4}  {indent}{line}"
    if not any(isinstance(event, RunEnded) for event in events):
        yield "      the record stops here: the program was cut off"

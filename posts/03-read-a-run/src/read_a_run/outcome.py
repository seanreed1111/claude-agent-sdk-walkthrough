"""Did the run do its job? Reads the result, and doesn't take "success" for an answer."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

from claude_agent_sdk import Message, ResultError, ResultMessage


@dataclass(frozen=True)
class Outcome:
    """What a person or a program needs to know after a run."""

    problem: str | None  # why the job isn't done, or None
    refused: tuple[str, ...] = ()  # tools that were denied along the way

    def __str__(self) -> str:
        text = "done" if self.problem is None else f"NOT done: {self.problem}"
        return f"{text} (refused: {', '.join(self.refused)})" if self.refused else text


async def last_result(messages: AsyncIterator[Message]) -> ResultMessage:
    """Read the whole stream and keep the last result.

    A failed run yields its error result first and raises ``ResultError`` after it, so by
    then we already have what we need. Any other exception is a crash and passes through.
    """
    result: ResultMessage | None = None
    try:
        async for message in messages:
            if isinstance(message, ResultMessage):
                result = message
    except ResultError:
        if result is None:
            raise
    if result is None:
        raise RuntimeError("the run ended without a result")
    return result


def read_outcome(result: ResultMessage, *, wrote_report: bool) -> Outcome:
    refused = tuple(sorted({denial["tool_name"] for denial in result.permission_denials or []}))
    problem = None
    if result.is_error:
        detail = result.result or "; ".join(result.errors or [])
        problem = f"the run failed ({result.subtype}): {detail}"
    elif result.structured_output is None:
        problem = "no data came back"
    elif not wrote_report:
        problem = "report.md was not written"
    return Outcome(problem, refused)


def file_stamp(path: Path) -> int | None:
    """When the file last changed, so last night's report can't pass for tonight's."""
    return path.stat().st_mtime_ns if path.exists() else None

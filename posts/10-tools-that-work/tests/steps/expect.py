"""How the checks say what is missing: one plain message, without a traceback."""

from __future__ import annotations

from collections.abc import Iterable

import pytest

from tools_that_work.jobs import EASY
from tools_that_work.lab import Played
from tools_that_work.what_was_sent import ToolCall


def expect(is_true: bool, message: str) -> None:
    if not is_true:
        pytest.fail(message, pytrace=False)


def listed(items: Iterable[object]) -> str:
    return ", ".join(map(str, items)) or "none"


def last_error(played: Played, title: str | None = None) -> str:
    """What the model read last, about one wish or about any."""
    errors = [
        f"{c.name} said: {' '.join(c.result.split())[:200]}"
        for c in played.calls
        if c.failed and (title is None or c.input.get("title") == title)
    ]
    return f" The last error: {errors[-1]}" if errors else ""


def expect_full_run(played: Played) -> None:
    """Before anything else: did the run get as far as the check needs?"""
    report = played.report
    expect(
        report.outcome == "success" and not report.answer.startswith("API Error"),
        f"The {played.job.name} job didn't finish: {report.outcome}, {report.answer[:200]!r}",
    )
    expect(
        bool(played.tools),
        "The model got no tools. Does rooms_server still return create_sdk_mcp_server(...)?",
    )


def expect_easy_still_works(played: Played) -> None:
    assert played.job is EASY
    expect_full_run(played)
    expect(
        not played.problems,
        f"Even the easy job goes wrong now: {listed(played.problems.values())}."
        f"{last_error(played)}",
    )


def result_of(calls: list[ToolCall]) -> ToolCall:
    """The last answer of tools that were called directly."""
    expect(bool(calls), "The tools couldn't be called. Does `uv run lesson run` still work?")
    return calls[-1]

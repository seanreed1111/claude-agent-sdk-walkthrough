"""How the checks say what is missing: one plain message, without a traceback."""

from __future__ import annotations

from collections.abc import Iterable

import pytest

from tools_that_work.jobs import EASY
from tools_that_work.lab import Played


def expect(is_true: bool, message: str) -> None:
    if not is_true:
        pytest.fail(message, pytrace=False)


def listed(items: Iterable[object]) -> str:
    return ", ".join(map(str, items)) or "none"


def last_error(played: Played) -> str:
    errors = [
        f"{c.name} said: {' '.join(c.result.split())[:200]}" for c in played.calls if c.failed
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

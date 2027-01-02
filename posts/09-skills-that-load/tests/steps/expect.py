"""How the checks say what is missing: one plain message, without a traceback."""

from __future__ import annotations

from collections.abc import Iterable

import pytest

from skills_that_load.lab import Played


def expect(is_true: bool, message: str) -> None:
    if not is_true:
        pytest.fail(message, pytrace=False)


def listed(items: Iterable[object]) -> str:
    return ", ".join(map(str, items)) or "none"


def expect_full_run(played: Played) -> None:
    """Before anything else: did the run get as far as the check needs?"""
    report = played.report
    expect(
        report.outcome == "success" and not report.answer.startswith("API Error"),
        f"The {played.job.name} job didn't finish: {report.outcome}, {report.answer[:200]!r}, "
        f"missing skills: {listed(report.missing)}",
    )
    refused = next((c for c in played.all_calls if "has been denied" in c.result), None)
    expect(
        len(played.desk.actions) == len(played.job.tickets),
        f"The {played.job.name} job has {len(played.job.tickets)} tickets, and the run didn't "
        f"finish all of them: {len(played.desk.actions)} were answered."
        + (f" {refused.name} was refused. Is it in allowed_tools=?" if refused else ""),
    )

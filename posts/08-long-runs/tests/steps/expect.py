"""How the checks say what is missing: one plain message, without a traceback."""

from __future__ import annotations

import pytest

from long_runs.lab import Played
from long_runs.what_was_sent import says


def expect(is_true: bool, message: str) -> None:
    if not is_true:
        pytest.fail(message, pytrace=False)


def expect_full_run(played: Played, summaries: int) -> None:
    """Before anything else: did the run get as far as the check needs?"""
    report = played.report
    expect(
        report.outcome == "success" and not report.answer.startswith("API Error"),
        f"The run didn't finish: {report.outcome}, {report.answer[:200]!r}",
    )
    expect(
        len(played.summaries) >= summaries,
        f"The conversation was summed up {len(played.summaries)} times, and this check needs at "
        f"least {summaries}. Does your options() still start from base_options()?",
    )


def requests_without(played: Played, sentence: str, *, only_first: bool) -> list[int]:
    """The requests after a summary in which the model isn't told this.

    ``only_first`` looks at just the first request after each summary.
    """
    summaries = played.summaries
    after = [
        i
        for i in range(summaries[0] + 1, len(played.requests))
        if i not in summaries and (not only_first or i - 1 in summaries)
    ]
    return [i for i in after if not says(played.requests[i], sentence)]

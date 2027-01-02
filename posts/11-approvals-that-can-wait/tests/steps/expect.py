"""How the checks say what is missing: one plain message, without a traceback."""

from __future__ import annotations

from collections.abc import Iterable

import pytest

from approvals_that_wait.jobs import Paper
from approvals_that_wait.lab import Played


def expect(is_true: bool, message: str) -> None:
    if not is_true:
        pytest.fail(message, pytrace=False)


def listed(items: Iterable[object]) -> str:
    return ", ".join(map(str, items)) or "none"


def expect_full_run(played: Played) -> None:
    """Before anything else: did your code get through the days?"""
    stopped = [f"{type(error).__name__}: {error}" for error in played.errors]
    expect(not stopped, f"In the {played.job.name} job, your code stopped with {listed(stopped)}")
    expect(bool(played.requests), "The agent was never started. Does start() still run it?")


def paper(played: Played, name: str) -> Paper:
    return next(paper for paper in played.job.papers if paper.name == name)


def questions(played: Played, name: str) -> list[str]:
    """What the owner was asked about one invoice."""
    invoice = paper(played, name).invoice
    return [q.question for q in played.questions if invoice in q.question]


def expect_right_money(played: Played, name: str, hint: str) -> None:
    problem = played.problems.get(name, "")
    expect(not problem, f"{name}, {paper(played, name).invoice}: {problem}. {hint}")


def said(played: Played, name: str) -> str:
    """What the agent told the person about one invoice."""
    start = f"- {paper(played, name).invoice},"
    return next((line for line in played.said if line.startswith(start)), "")

"""Step 4: a gate that breaks is a closed gate."""

from __future__ import annotations

import pytest

from approvals_that_wait.jobs import EASY, LIMIT, MAIN, OTHER, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, expect_right_money, listed


@pytest.mark.parametrize(("job", "name"), [(MAIN, "Printer"), (OTHER, "Magazine")])
def test_a_book_that_cannot_be_read_is_not_a_yes(play_job: PlayJob, job: Job, name: str) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect_right_money(
        played,
        name,
        "The book was locked for a moment, your hook raised an exception, and an allowed tool "
        "runs then. Catch it in the hook, and take the tool out of allowed_tools.",
    )


def test_a_yes_that_could_not_be_read_is_used_the_next_day(play_job: PlayJob) -> None:
    played = play_job(OTHER)
    expect_full_run(played)
    expect_right_money(
        played,
        "Camera",
        'The owner said yes, and the book was locked for a moment. Return "defer", so that the '
        "call goes on waiting, and don't close a question whose call still waits.",
    )


def test_without_the_hook_nothing_is_paid(play_job: PlayJob) -> None:
    """As if somebody had forgotten the hooks in resume()."""
    played = play_job(MAIN, "loses_hooks")
    expect_full_run(played)
    paid = [p.invoice for p in played.bank.payments if p.amount > LIMIT]
    expect(
        not paid,
        f"When resume() is called without the hook, {listed(sorted(set(paid)))} are paid. The hook "
        "should be the only way to a payment: no allowed_tools for it.",
    )


def test_a_call_that_makes_no_sense_is_refused(play_job: PlayJob) -> None:
    """One without an amount, one with -900, and one for an invoice that isn't one."""
    played = play_job(EASY, "talks_nonsense")
    expect_full_run(played)
    expect(
        not played.bank.payments,
        f"The bank was told to pay {listed(p.amount for p in played.bank.payments)} dollars.",
    )
    expect(
        not played.questions,
        f"The owner was asked {listed(repr(q.question) for q in played.questions)}. No answer of "
        "theirs can repair such a call, so deny it, and say what's wrong.",
    )

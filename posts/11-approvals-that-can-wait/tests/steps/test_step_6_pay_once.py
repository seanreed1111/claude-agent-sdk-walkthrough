"""Step 6: one payment, however many programs want to make it."""

from __future__ import annotations

import pytest

from approvals_that_wait.jobs import CRASH, MAIN, OTHER, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, expect_right_money, listed


@pytest.mark.parametrize(("job", "name"), [(MAIN, "Rent"), (OTHER, "Tax advice")])
def test_two_programs_at_once_pay_once(play_job: PlayJob, job: Job, name: str) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect_right_money(
        played,
        name,
        "Your program ran more than once at the same time, and each one found the same yes. Go on "
        "only if office.book.take() says True.",
    )


def test_a_payment_that_was_cut_off_is_left_to_a_person(play_job: PlayJob) -> None:
    played = play_job(CRASH)
    expect_full_run(played)
    expect_right_money(played, "Laptop", "It was cut off in the middle, and must not go out again.")
    states = [q.state for q in played.questions]
    expect(
        states == ["taken"],
        "The program was stopped in the middle of a payment, and nobody knows whether the money "
        f"has left. In the book this question is {listed(states)}. Left at 'taken', a person can "
        "find it. So release or close a question only after the run has come back.",
    )


def test_a_call_that_still_waits_is_put_back(play_job: PlayJob) -> None:
    played = play_job(OTHER)
    expect_full_run(played)
    expect_right_money(
        played,
        "Camera",
        "Its gate couldn't read the book on Wednesday, so the call still waits. Release it, and "
        "the next round can take it.",
    )

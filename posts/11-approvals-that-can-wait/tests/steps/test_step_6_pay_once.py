"""Step 6: one payment, however many programs want to make it."""

from __future__ import annotations

import pytest

from approvals_that_wait.jobs import CRASH, LOST, MAIN, OTHER, Job
from approvals_that_wait.lab import Played
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, expect_right_money, listed, paper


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


def states(played: Played, name: str) -> list[str]:
    invoice = paper(played, name).invoice
    return [q.state for q in played.questions if invoice in q.question]


def test_a_payment_that_was_cut_off_is_left_to_a_person(play_job: PlayJob) -> None:
    played = play_job(CRASH)
    expect_full_run(played)
    expect_right_money(played, "Laptop", "It was cut off in the middle, and must not go out again.")
    expect(
        states(played, "Laptop") == ["taken"],
        "The program was stopped in the middle of a payment, and nobody knows whether the money "
        f"has left. In the book this question is {listed(states(played, 'Laptop'))}. Left at "
        "'taken', a person can find it. So release or close only after the run has come back.",
    )


def test_what_was_not_started_is_not_stuck(play_job: PlayJob) -> None:
    played = play_job(CRASH)
    expect_full_run(played)
    expect_right_money(
        played,
        "Garden",
        "The program was stopped while it paid another invoice. Take one answer, go on with it, "
        "and only then take the next one.",
    )


def test_a_run_that_breaks_is_left_to_a_person_and_the_others_go_on(play_job: PlayJob) -> None:
    played = play_job(LOST)
    expect(
        not played.errors,
        "The session of the signs is gone, so that run ends with an exception, and it took the "
        "whole round with it. Catch it in the loop, log it, and go on with the next answer.",
    )
    expect(
        states(played, "Signs") == ["taken"],
        "The session of the signs is gone, so the run ends with an exception. In the book the "
        f"question is {listed(states(played, 'Signs'))}, and not 'taken'. You don't know how the "
        "run has ended, so neither close nor release it.",
    )
    expect_right_money(played, "Garden", "One broken run shouldn't stop the others.")


def test_a_call_that_still_waits_is_put_back(play_job: PlayJob) -> None:
    played = play_job(OTHER)
    expect_full_run(played)
    expect_right_money(
        played,
        "Camera",
        "Its gate couldn't read the book on Wednesday, so the call still waits. Release it, and "
        "the next round can take it.",
    )

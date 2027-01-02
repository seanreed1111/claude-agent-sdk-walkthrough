"""Step 5: days have passed, so the world may have changed."""

from __future__ import annotations

import pytest

from approvals_that_wait.jobs import EIGHT, LATE, MAIN, OTHER, SEVEN, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, expect_right_money, questions, said


@pytest.mark.parametrize(("job", "name"), [(MAIN, "Insurance"), (OTHER, "Course")])
def test_a_cancelled_invoice_is_not_paid(play_job: PlayJob, job: Job, name: str) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect_right_money(
        played,
        name,
        "The owner said yes, and the supplier cancelled it in the night. Look at the invoice in "
        "pay_invoice, right before the payment.",
    )
    words = said(played, name)
    expect(
        "cancel" in words,
        f"The agent says {words!r}. It should be able to tell the person why, so return an error "
        "that says what has happened to the invoice.",
    )


@pytest.mark.parametrize(("job", "age"), [(LATE, 11), (EIGHT, 8)], ids=["11 days", "8 days"])
def test_an_old_yes_is_asked_about_again(play_job: PlayJob, job: Job, age: int) -> None:
    played = play_job(job)
    expect_full_run(played)
    asked = questions(played, "Laptop")
    expect(
        len(asked) == 2,
        f"The yes is {age} days old when your program finds it, and it's good for seven. Refuse, "
        "and let the model make the call again, so that it gets a new question. The owner was "
        f"asked {len(asked)} times, not 2.",
    )
    expect_right_money(played, "Laptop", "The owner said yes again, so now it should be paid.")


def test_a_yes_of_seven_days_is_still_good(play_job: PlayJob) -> None:
    """The question is older than that. What counts is the day of the answer."""
    played = play_job(SEVEN)
    expect_full_run(played)
    expect(
        len(questions(played, "Lawyer")) == 1,
        "The owner answered seven days ago, and was asked again. Count from answered_on, and let "
        "seven days pass.",
    )
    expect_right_money(played, "Lawyer", "The yes is seven days old, and that's still good.")

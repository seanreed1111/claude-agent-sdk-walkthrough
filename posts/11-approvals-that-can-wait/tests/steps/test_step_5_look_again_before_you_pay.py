"""Step 5: days have passed, so the world may have changed."""

from __future__ import annotations

import pytest

from approvals_that_wait.jobs import LATE, MAIN, OTHER, Job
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


def test_an_old_yes_is_asked_about_again(play_job: PlayJob) -> None:
    played = play_job(LATE)
    expect_full_run(played)
    asked = questions(played, "Laptop")
    expect(
        len(asked) == 2,
        "The yes is from March 1, and your program used it on March 12. After VALID_FOR, refuse "
        f"and let the model make the call again. The owner was asked {len(asked)} times, not 2.",
    )
    expect_right_money(played, "Laptop", "The owner said yes again, so now it should be paid.")

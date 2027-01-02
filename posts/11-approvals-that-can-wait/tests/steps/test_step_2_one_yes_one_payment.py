"""Step 2: a yes is for one call, and not for everything that the session does next."""

from __future__ import annotations

import pytest

from approvals_that_wait.jobs import EASY, MAIN, OTHER, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, expect_right_money, questions


@pytest.mark.parametrize(("job", "name"), [(MAIN, "Desk"), (OTHER, "Carpet"), (OTHER, "Curtains")])
def test_the_second_invoice_of_a_mail_has_its_own_question(
    play_job: PlayJob, job: Job, name: str
) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect_right_money(
        played,
        name,
        "The yes was for the first invoice in this mail. Look the question up by the id of the "
        "call, which your hook gets as its second argument.",
    )
    expect(
        len(questions(played, name)) == 1,
        f"The owner was asked {len(questions(played, name))} times about {name}.",
    )


@pytest.mark.parametrize(("job", "name"), [(MAIN, "Chairs"), (OTHER, "Lamps")])
def test_the_first_invoice_is_still_paid(play_job: PlayJob, job: Job, name: str) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect_right_money(played, name, "The owner said yes to this one.")


def test_the_same_payment_again_needs_a_yes_again(play_job: PlayJob) -> None:
    """A model that has paid, and makes exactly the same call once more."""
    played = play_job(EASY, "pays_again")
    expect_full_run(played)
    yeses = [q for q in played.questions if q.answer]
    expect(
        len(played.bank.payments) <= len(yeses),
        f"The model paid, and then made the same call again. There are {len(yeses)} yeses and "
        f"{len(played.bank.payments)} payments. The same inputs aren't the same call, and only "
        "the id tells them apart.",
    )

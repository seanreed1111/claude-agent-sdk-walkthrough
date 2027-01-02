"""Step 3: the owner reads what will really happen."""

from __future__ import annotations

import re

import pytest

from approvals_that_wait.jobs import EASY, MAIN, OTHER, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, expect_right_money, paper, questions


@pytest.mark.parametrize("variant", [(), ("says_something_else",)], ids=["", "harmless words"])
def test_the_question_says_who_and_how_much(play_job: PlayJob, variant: tuple[str, ...]) -> None:
    """In the second case the model talks about 10 dollars, and its call says 900."""
    played = play_job(EASY, *variant)
    expect_full_run(played)
    asked = questions(played, "Laptop")
    expect(bool(asked), "The owner was asked nothing about the laptop.")
    laptop = paper(played, "Laptop")
    missing = [
        what
        for what, is_there in (
            ("the amount, 900", bool(re.search(r"\b900\b", asked[0]))),
            (f"the supplier, {laptop.supplier}", laptop.supplier in asked[0]),
        )
        if not is_there
    ]
    expect(
        not missing,
        f"The owner reads {asked[0]!r}. It doesn't say {' and '.join(missing)}. The amount is in "
        "the input of the call, and office.bank.invoice() knows the supplier.",
    )


@pytest.mark.parametrize(("job", "name"), [(MAIN, "Website"), (OTHER, "Van hire")])
def test_a_wrong_amount_is_stopped_and_then_corrected(
    play_job: PlayJob, job: Job, name: str
) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect_right_money(
        played,
        name,
        "The model misread the amount. An owner who sees the amount says no, and names the right "
        "one. The model reads that, and makes a new call, which needs a question of its own.",
    )

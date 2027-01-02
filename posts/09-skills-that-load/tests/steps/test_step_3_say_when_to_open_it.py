"""Step 3: does the model open the right skill by itself?"""

from __future__ import annotations

import pytest

from skills_that_load.jobs import DAMAGED_PARCELS, MAIN, OTHER, REFUND_RULES, SIMPLE, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, listed

LONGEST = 1_536  # Claude Code 2.1.358 cuts off what comes after this


@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
def test_the_skills_are_opened_without_being_asked_for(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    expect_full_run(played)
    unopened = [name for name in (REFUND_RULES, DAMAGED_PARCELS) if name not in played.opened]
    expect(
        not unopened,
        f"In the {job.name} job the model never opened {listed(unopened)}. Its description has to "
        "say when to open it, in the words that customers use: refund, money back, return, "
        "broken, damaged.",
    )


@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
def test_late_and_damaged_orders_are_answered_by_the_rules(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    expect_full_run(played)
    affordable = {ticket.number for ticket in job.tickets if ticket.price_usd <= 150}
    wrong = [number for number in played.wrong if number in affordable]
    expect(
        not wrong,
        f"These tickets were answered against the rules: {listed(wrong)}. Did you change more "
        "than the description?",
    )


def test_a_question_about_something_else_opens_nothing(play_job: PlayJob) -> None:
    played = play_job(SIMPLE)
    expect_full_run(played)
    expect(
        not played.opened,
        f"Nobody asked for money, and the model opened {listed(played.opened)}.",
    )


def test_the_descriptions_arrive_whole(play_job: PlayJob) -> None:
    played = play_job(MAIN)
    expect_full_run(played)
    long = [name for name, text in played.offered.items() if len(text) >= LONGEST]
    expect(not long, f"Too long, so the end is cut off: {listed(long)}.")

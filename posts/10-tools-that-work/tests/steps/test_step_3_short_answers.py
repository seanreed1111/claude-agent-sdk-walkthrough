"""Step 3: does the model get to see what it asked for?"""

from __future__ import annotations

import pytest

from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_easy_still_works, expect_full_run, listed
from tools_that_work.jobs import EASY, MAIN, OTHER, Job

LONGEST = 3_000


@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
def test_every_answer_arrives_whole_and_is_short(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    expect_full_run(played)
    cut = sorted({c.name for c in played.calls if c.was_cut})
    expect(
        not cut,
        f"Claude Code cut the answers of {listed(cut)}, because they're too long. The model saw "
        "the first 2,000 characters and didn't know what it was missing. Ask for the day as well.",
    )
    long = {c.name: len(c.result) for c in played.calls if len(c.result) > LONGEST}
    expect(
        not long,
        f"These answers are longer than {LONGEST:,} characters: {long}. Leave out what nobody "
        "asked for.",
    )


@pytest.mark.parametrize(("job", "title"), [(MAIN, "Client call"), (OTHER, "Yoga")])
def test_a_taken_room_is_seen(play_job: PlayJob, job: Job, title: str) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect(
        title not in played.problems,
        f"{title}: {played.problems.get(title)}. The booking was in the system all the time, and "
        "the model never saw it. Keep each booking on a line with its times, like "
        "'10:00 to 11:00: Sales call'.",
    )


def test_the_easy_job_still_works(play_job: PlayJob) -> None:
    expect_easy_still_works(play_job(EASY))

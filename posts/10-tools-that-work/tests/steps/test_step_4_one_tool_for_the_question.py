"""Step 4: who compares the times, the model or your code?"""

from __future__ import annotations

import pytest

from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_easy_still_works, expect_full_run, listed
from tools_that_work.jobs import EASY, MAIN, OTHER, Job


@pytest.mark.parametrize(("job", "title"), [(MAIN, "Planning"), (OTHER, "Budget")])
def test_a_booking_that_started_earlier_counts(play_job: PlayJob, job: Job, title: str) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect(
        title not in played.problems,
        f"{title}: {played.problems.get(title)}. The other booking starts earlier and is still "
        "going on. Give the model a tool find_free_rooms(day, start, end, people) that compares "
        "the times itself, in place of get_rooms and get_bookings.",
    )


@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
def test_a_model_that_does_not_look_takes_no_room_from_others(play_job: PlayJob, job: Job) -> None:
    played = play_job(job, "skips_looking")
    expect_full_run(played)
    taken = [f"{title}: {what}" for title, what in played.problems.items() if "taken" in what]
    expect(
        not taken,
        f"This model booked without looking, and create_booking let it. {listed(taken)}. Check "
        "once more right before you book.",
    )


def test_a_refusal_names_rooms_that_are_free(play_job: PlayJob) -> None:
    played = play_job(MAIN, "skips_looking")
    expect_full_run(played)
    lost = [title for title, what in played.problems.items() if what == "not booked"]
    expect(
        not lost,
        f"The model was told that the room is taken, and not which one is free. It gave up on "
        f"{listed(lost)}.",
    )


def test_the_easy_job_still_works(play_job: PlayJob) -> None:
    expect_easy_still_works(play_job(EASY))

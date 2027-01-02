"""Step 5: what if the answer gets lost, and the model asks again?"""

from __future__ import annotations

from functools import partial

import anyio
import pytest

from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_easy_still_works, expect_full_run, listed
from tools_that_work.agent import MakeServer
from tools_that_work.jobs import ALIKE, EASY, MAIN, OTHER, Job
from tools_that_work.lab import play


@pytest.mark.parametrize(("job", "title"), [(MAIN, "Training"), (OTHER, "Retro")])
def test_a_lost_answer_leads_to_one_booking(play_job: PlayJob, job: Job, title: str) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect(
        title not in played.problems,
        f"{title}: {played.problems.get(title)}. The first booking had worked, and its answer got "
        "lost, so the model asked again. Look for the same booking before you make one.",
    )


def test_the_whole_job_again_changes_nothing(make_server: MakeServer) -> None:
    """Somebody presses the button twice, or the program is restarted."""
    system = MAIN.system()
    expect_full_run(anyio.run(partial(play, make_server, MAIN, system=system)))
    made = list(system.made)
    again = anyio.run(partial(play, make_server, MAIN, system=system))
    expect_full_run(again)
    new = [f"{b.title} in {b.room}" for b in system.made[len(made) :]]
    expect(
        not new,
        f"The same job ran twice, and the second run booked again: {listed(new)}. The model may "
        "come back with another room, so compare everything but the room.",
    )
    expect(
        "not booked" not in again.report.answer,
        "In the second run the agent told the person that something isn't booked, and it is. Say "
        "that it's booked already, and don't mark that as an error.",
    )


def test_bookings_that_only_look_alike_are_all_made(play_job: PlayJob) -> None:
    played = play_job(ALIKE)
    expect_full_run(played)
    expect(
        sorted(b.start.hour for b in played.system.made) == [9, 11],
        "There are two interviews on one day, and somebody else has one at the same time. Your "
        f"tool made {len(played.system.made)} bookings and not two. Compare the day, both times, "
        "the title and the member.",
    )


def test_the_easy_job_still_works(play_job: PlayJob) -> None:
    expect_easy_still_works(play_job(EASY))

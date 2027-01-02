"""Step 3: does the model get to see what it asked for?"""

from __future__ import annotations

import pytest

from tests.conftest import AskTools, PlayJob
from tests.steps.expect import expect, expect_easy_still_works, expect_full_run, listed, result_of
from tools_that_work.jobs import EASY, MAIN, OTHER, Job
from tools_that_work.rooms import InMemoryRooms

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
        "taken" not in played.problems.get(title, ""),
        f"{title}: {played.problems.get(title)}. The booking was in the system all the time, and "
        "the model never saw it. Keep each booking on a line with its times, like "
        "'10:00 to 11:00: Sales call'.",
    )
    expect(
        title not in played.problems,
        f"{title}: {played.problems.get(title)}. Does the list of rooms still say how many seats "
        "each has, like 'R-07: 10 seats'?",
    )


def test_the_easy_job_still_works(play_job: PlayJob) -> None:
    expect_easy_still_works(play_job(EASY))


def _has_get_bookings(play_job: PlayJob) -> bool:
    """From step 4 on it's gone, and there is nothing to ask."""
    return "get_bookings" in play_job(EASY).tools


def test_every_booking_of_the_day_is_there(play_job: PlayJob, ask_tools: AskTools) -> None:
    if not _has_get_bookings(play_job):
        return
    asked = ("get_bookings", {"room": "R-01", "day": "2027-03-03"})
    answer = result_of(ask_tools(asked, system=MAIN.system()))
    missing = [t for t in ("Breakfast", "Sales call", "Cleaning") if t not in answer.result]
    expect(
        not missing,
        f"R-01 has three bookings on March 3, and these aren't in the answer: {listed(missing)}. "
        "If you leave something out, say so.",
    )


def test_an_empty_day_is_said_in_words(play_job: PlayJob, ask_tools: AskTools) -> None:
    if not _has_get_bookings(play_job):
        return
    asked = ("get_bookings", {"room": "R-01", "day": "2027-03-03"})
    answer = result_of(ask_tools(asked, system=InMemoryRooms(MAIN.system().rooms())))
    expect(
        len(answer.result.split()) >= 3 and "no output" not in answer.result,
        f"Nobody has booked R-01, and the model reads {answer.result!r}. Say that there are none.",
    )

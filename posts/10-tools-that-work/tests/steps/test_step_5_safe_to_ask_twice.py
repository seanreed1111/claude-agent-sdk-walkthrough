"""Step 5: what if the answer gets lost, and the model asks again?"""

from __future__ import annotations

from functools import partial

import anyio
import pytest

from tests.conftest import AskTools, PlayJob
from tests.steps.expect import expect, expect_easy_still_works, expect_full_run, listed, result_of
from tools_that_work.agent import MakeServer
from tools_that_work.jobs import ALIKE, EASY, MAIN, OTHER, Job
from tools_that_work.lab import ask, play
from tools_that_work.rooms import NO_ANSWER, Booking, InMemoryRooms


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
    wanted = sorted((w.day, w.start, w.end) for w in ALIKE.wishes if w.title == "Interview")
    made = sorted((b.day, b.start, b.end) for b in played.system.made if b.title == "Interview")
    missing = [
        f"{day:%B} {day.day} from {start:%H:%M} to {end:%H:%M}"
        for day, start, end in wanted
        if (day, start, end) not in made
    ]
    expect(
        made == wanted,
        "There are four interviews, each at another time or on another day, and somebody else has "
        f"one too. Not booked: {listed(missing)}. Compare the day, both times, the title and the "
        "member.",
    )


def test_the_easy_job_still_works(play_job: PlayJob) -> None:
    expect_easy_still_works(play_job(EASY))


def test_a_call_that_never_arrived_is_made_again(play_job: PlayJob) -> None:
    """To your tool, it looks the same as an answer that got lost."""
    played = play_job(ALIKE)
    expect_full_run(played)
    (said,) = [line for line in played.report.answer.splitlines() if "Review" in line]
    expect(
        [b.title for b in played.system.made].count("Review") == 1,
        f"The call for the review got lost on its way, so nothing was booked. The agent says "
        f"{said!r}. A TimeoutError says nothing about the booking, so don't call it a success.",
    )


TRAINING = {"room": "R-08", "day": "2027-03-03", "start": "16:00", "end": "17:00"}
BOOK_TRAINING = ("create_booking", {**TRAINING, "title": "Training", "member": "M-17"})


def test_the_model_learns_what_a_lost_answer_means(ask_tools: AskTools) -> None:
    first, second = ask_tools(BOOK_TRAINING, BOOK_TRAINING, system=MAIN.system())
    expect(
        first.failed and first.result.strip() != NO_ANSWER,
        f"The answer got lost, and the model reads {first.result!r}. Catch the TimeoutError, and "
        "say that it may be booked or not, and that the same call can be sent again.",
    )
    expect(
        not second.failed and "R-08" in second.result,
        f"The same call for R-08 a second time says {second.result[:200]!r}. It's booked already, "
        "so say that, with the room. Look for the same booking first, and for a taken room after.",
    )


def test_a_surprise_goes_into_the_log_and_not_to_the_model(make_server: MakeServer) -> None:
    secret = "https://svc:FAKEFAKEFAKE@rooms.internal"

    class Unreachable(InMemoryRooms):
        async def book(self, booking: Booking) -> None:
            raise ConnectionError(secret)

    system = Unreachable(MAIN.system().rooms())
    answer = result_of(anyio.run(partial(ask, make_server, BOOK_TRAINING, system=system)))
    expect(
        answer.failed and secret not in answer.result,
        f"The booking system couldn't be reached, and the model reads {answer.result!r}, with a "
        "password in it. Catch every other Exception, log it, and answer with a sentence of yours.",
    )

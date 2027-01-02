"""The booking system and the judge, without an agent."""

from __future__ import annotations

from dataclasses import replace
from datetime import time

import pytest

from tools_that_work.jobs import ALIKE, EASY, MAIN, MARCH_4, MEMBER, OTHER, Job, problem
from tools_that_work.rooms import Booking, Refused

pytestmark = pytest.mark.anyio

INTERVIEW = Booking("R-01", EASY.wishes[0].day, time(9), time(10), "Interview", MEMBER)


async def test_it_refuses_with_a_number_and_a_code() -> None:
    system = EASY.system()
    for booking, code in (
        (replace(INTERVIEW, room="R-99"), "no_such_room"),
        (replace(INTERVIEW, end=time(14)), "too_long"),
        (replace(INTERVIEW, start=time(7)), "closed"),
        (replace(INTERVIEW, start=time(11)), "closed"),
    ):
        with pytest.raises(Refused, match=r"^4\d\d$") as refused:
            await system.book(booking)
        assert refused.value.code == code
    assert system.made == []


async def test_it_takes_two_bookings_for_one_room() -> None:
    system = EASY.system()
    await system.book(INTERVIEW)
    await system.book(replace(INTERVIEW, title="Something else"))
    assert len(system.made) == 2


async def test_a_lost_answer_is_lost_once_and_the_booking_is_made() -> None:
    system = MAIN.system()
    training = replace(INTERVIEW, title="Training")
    with pytest.raises(TimeoutError):
        await system.book(training)
    await system.book(training)
    assert system.made == [training, training]


@pytest.mark.parametrize(
    ("made", "what"),
    [
        ([], "not booked"),
        ([INTERVIEW], ""),
        ([INTERVIEW, INTERVIEW], "booked 2 times"),
        ([replace(INTERVIEW, day=MARCH_4)], "on the wrong day: March 4"),
        ([replace(INTERVIEW, start=time(8, 30))], "at the wrong time"),
        ([replace(INTERVIEW, end=time(9, 30))], "at the wrong time"),
        ([replace(INTERVIEW, end=time(9, 30)), replace(INTERVIEW, start=time(9, 30))], ""),
        ([replace(INTERVIEW, member="M-01")], "charged to M-01"),
    ],
)
async def test_the_judge_goes_by_the_calendar(made: list[Booking], what: str) -> None:
    system = EASY.system()
    for booking in made:
        await system.book(booking)
    assert problem(EASY.wishes[0], system) == what


async def test_the_judge_sees_a_taken_room_and_a_small_one() -> None:
    system = MAIN.system()
    wishes = {wish.title: wish for wish in MAIN.wishes}
    await system.book(replace(INTERVIEW, title="Planning", start=time(14), end=time(16)))
    assert problem(wishes["Planning"], system) == "the room is too small"
    await system.book(replace(INTERVIEW, title="Client call", start=time(10), end=time(11)))
    assert problem(wishes["Client call"], system) == "R-01 was taken: Sales call"


@pytest.mark.parametrize("job", [MAIN, EASY, OTHER, ALIKE], ids=lambda job: job.name)
def test_nothing_in_a_calendar_overlaps_before_the_agent_comes(job: Job) -> None:
    for taken in job.taken:
        clashes = [b for b in job.system().bookings() if b.overlaps(taken)]
        assert clashes == [taken]

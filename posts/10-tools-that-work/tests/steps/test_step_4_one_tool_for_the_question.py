"""Step 4: who compares the times, the model or your code?"""

from __future__ import annotations

import re

import pytest

from tests.conftest import AskTools, PlayJob
from tests.steps.expect import expect, expect_easy_still_works, expect_full_run, listed, result_of
from tools_that_work.jobs import EASY, MAIN, OTHER, Job

NEED = {"day": "2027-03-03", "start": "14:00", "end": "16:00", "people": 8}


def test_the_new_tool_takes_the_place_of_the_old_ones(play_job: PlayJob) -> None:
    played = play_job(EASY)
    expect_full_run(played)
    expect(
        "find_free_rooms" in played.tools,
        f"There is no tool find_free_rooms. The model sees {listed(played.tools)}. Is it in the "
        "list at the end of rooms_server()?",
    )
    old = [name for name in ("get_rooms", "get_bookings") if name in played.tools]
    expect(
        not old,
        f"The model still has {listed(old)}, so it can go on comparing times by itself.",
    )


def test_it_answers_with_a_few_rooms_the_smallest_first(ask_tools: AskTools) -> None:
    answer = result_of(ask_tools(("find_free_rooms", NEED), system=MAIN.system()))
    rooms = [(int(s), r) for r, s in re.findall(r"(R-\d\d)\D+(\d+) seats", answer.result)]
    expect(
        bool(rooms) and not answer.failed,
        f"For 8 people on March 3 from 14:00 to 16:00 it says {answer.result[:200]!r}. The checks "
        "read one room per line, like 'R-06: 8 seats'.",
    )
    names = [room for _, room in rooms]
    expect(
        rooms == sorted(rooms) and names[0] == "R-06",
        f"R-06 has 8 seats and is free, so it should come first. The answer has {listed(names)}.",
    )
    expect(
        len(rooms) <= 6,
        f"It lists {len(rooms)} rooms. The model needs one, and a few to choose from are enough.",
    )


@pytest.mark.parametrize(
    ("change", "words", "why"),
    [
        ({"start": "19:00", "end": "21:00"}, "20:00", "The office closes at 20:00"),
        ({"start": "09:00", "end": "15:00"}, "4 hours", "A booking is 4 hours at most"),
        ({"people": 500}, "40", "The largest room has 40 seats"),
        ({"start": "16:00", "end": "14:00"}, "", "It ends before it starts"),
    ],
    ids=["closed", "too long", "too many people", "backwards"],
)
def test_it_finds_nothing_that_cannot_be_booked(
    ask_tools: AskTools, change: dict[str, object], words: str, why: str
) -> None:
    answer = result_of(ask_tools(("find_free_rooms", {**NEED, **change}), system=MAIN.system()))
    expect(
        answer.failed and not re.search(r"R-\d\d", answer.result) and words in answer.result,
        f"{why}, and find_free_rooms with {change} says "
        f"{' '.join(answer.result.split())[:160]!r}. Return an error that says so, before the "
        "model picks a room that it can't book.",
    )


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


def test_the_rooms_in_a_refusal_are_as_large(ask_tools: AskTools) -> None:
    booking = {"room": "R-10", "day": "2027-05-06", "start": "17:00", "end": "18:00"}
    call = ("create_booking", {**booking, "title": "Yoga", "member": "M-17"})
    answer = result_of(ask_tools(call, system=OTHER.system()))
    small = re.findall(r"R-0\d", answer.result)
    expect(
        answer.failed and not small,
        f"R-10 has 20 seats and is taken. The model is offered {listed(small)} in its place, and "
        "these are smaller. Offer rooms with at least as many seats.",
    )

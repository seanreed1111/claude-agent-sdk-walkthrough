"""Steps 7 and 8 of the blog post: many tools, and slow tools."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions

from tools_that_work.cli import main
from tools_that_work.further.building import SERVICES, VERBS, Building, building_server
from tools_that_work.further.lab import (
    ERRANDS,
    NO_SUCH_TOOL,
    AddTools,
    all_in_full,
    ask_for_a_week,
    book_side_by_side,
    book_without_an_answer,
    call_tools,
    find_tools,
    in_full,
    play_visit,
)
from tools_that_work.further.show import LEGEND, edited, in_a_hurry, one_second, without_the_thread
from tools_that_work.further.slow_rooms import SlowRooms
from tools_that_work.further.step_7 import with_many_tools
from tools_that_work.further.step_8 import LAST_LIMIT_MS, PATIENCE, with_a_last_limit
from tools_that_work.jobs import EASY, MAIN
from tools_that_work.load import answer, further, load_tools
from tools_that_work.rooms import Booking

ROOT = Path(__file__).parents[1]
pytestmark = pytest.mark.anyio


# --- Step 7 ---------------------------------------------------------------------------------


def test_the_building_has_48_tools() -> None:
    assert len(SERVICES) * len(VERBS) == 48


@pytest.mark.parametrize(
    ("add", "has_clear_names", "prompt", "missing"),
    [
        (all_in_full, False, "", []),
        (all_in_full, True, "", []),
        (with_many_tools, False, "", list(ERRANDS)),
        (with_many_tools, False, LEGEND, []),
        (with_many_tools, True, "", []),
    ],
)
async def test_a_tool_that_is_searched_needs_a_name_that_says_what_it_is_for(
    add: AddTools, has_clear_names: bool, prompt: str, missing: list[str]
) -> None:
    played = await play_visit(
        load_tools(answer(6)), add, has_clear_names=has_clear_names, prompt=prompt
    )
    assert played.missing == missing
    assert played.answer.count(NO_SUCH_TOOL) == len(missing)
    assert "Interview: booked" in played.answer


async def test_only_the_rooms_are_there_from_the_start() -> None:
    tools = load_tools(answer(6))
    everything = await play_visit(tools, all_in_full, has_clear_names=True)
    searched = await play_visit(tools, with_many_tools, has_clear_names=True)
    ours = {name for name in in_full(everything.requests[0]) if name.startswith("mcp__")}
    assert len(ours) == 50
    assert in_full(searched.requests[0]).keys() == {
        "ToolSearch",
        "mcp__rooms__find_free_rooms",
        "mcp__rooms__create_booking",
    }
    assert searched.sent_first * 5 < everything.sent_first


async def test_what_was_found_stays_for_the_rest_of_the_run() -> None:
    played = await play_visit(load_tools(answer(6)), with_many_tools, has_clear_names=True)
    found = "mcp__building__book_parking_space"
    first = next(i for i, request in enumerate(played.requests) if found in in_full(request))
    assert all(found in in_full(request) for request in played.requests[first:])


async def test_every_service_is_found_by_a_word_that_people_use() -> None:
    """The test to write for tools of your own. It needs no real model."""
    people_say = {
        "parking": "parking_space",
        "coffee": "lunch",
        "bags": "locker",
        "badge": "visitor_badge",
        "parcel": "parcel_pickup",
        "print": "print_job",
        "cleaning": "extra_cleaning",
        "bike": "bike_stand",
        "phone": "phone_booth",
        "screen": "projector",
        "desk": "desk",
        "shower": "shower",
    }
    assert sorted(people_say.values()) == sorted(service.thing for service in SERVICES)
    server = building_server(Building(), has_clear_names=True)
    found = await find_tools(server, *people_say)
    assert {words: f"book_{thing}" in found[words] for words, thing in people_say.items()} == {
        words: True for words in people_say
    }


async def test_the_search_compares_words_and_knows_no_others() -> None:
    server = building_server(Building(), has_clear_names=True)
    found = await find_tools(server, "posters", "poster", "guest", "somewhere to leave my bags")
    assert "book_print_job" in found["posters"]
    assert found["poster"] == found["guest"] == []
    assert "book_locker" not in found["somewhere to leave my bags"]  # small words count too


async def test_the_vendors_tools_are_not_found() -> None:
    server = building_server(Building(), has_clear_names=False)
    assert await find_tools(server, "parking space", "M01") == {
        "parking space": [],
        "M01": [f"m01_{verb}" for verb in ("book", "cancel", "change", "list")],
    }


# --- Step 8 ---------------------------------------------------------------------------------


def test_step_8_passes_every_check_of_the_lesson() -> None:
    checks = [sys.executable, "-m", "pytest", "-q", "tests/steps", f"--tools={further(8)}"]
    ran = subprocess.run(checks, cwd=ROOT, capture_output=True, text=True, check=False)
    assert ran.returncode == 0, ran.stdout


async def test_questions_run_side_by_side_only_if_they_are_marked_and_do_not_block(
    tmp_path: Path,
) -> None:
    at_once = {
        path.stem: (await ask_for_a_week(load_tools(path), 0.3)).most_at_once
        for path in (answer(6), without_the_thread(tmp_path), further(8))
    }
    assert at_once == {"step_6": 1, "without_the_thread": 1, "step_8": 5}


async def test_a_question_that_takes_too_long_says_that_nothing_was_changed(tmp_path: Path) -> None:
    hurried = edited(tmp_path, "hurried", "PATIENCE = 10.0", "PATIENCE = 0.1")
    week = await ask_for_a_week(load_tools(hurried), 1.0)
    assert len(week.calls) == 5
    assert all(
        call.failed and "this call has changed nothing" in call.result for call in week.calls
    )


@pytest.mark.parametrize(
    ("tools", "late_by", "times_booked"),
    [(answer(4), None, 2), (answer(6), None, 1), (answer(6), 2.5, 3)],
    ids=["step 4, lost", "step 6, lost", "step 6, late"],
)
async def test_after_claude_codes_limit_the_model_sends_it_again(
    tools: Path, late_by: float | None, times_booked: int
) -> None:
    """Looking first helps if the booking has arrived. It doesn't if it's still on its way."""
    ended = await book_without_an_answer(load_tools(tools), change=one_second, late_by=late_by)
    assert "timed out after 1s" in ended.told
    assert ended.times_booked == times_booked


async def test_without_a_limit_the_run_waits_and_nobody_is_told() -> None:
    ended = await book_without_an_answer(load_tools(answer(6)), stop_after=4)
    assert (ended.was_stopped, ended.told, ended.times_booked) == (True, "", 1)


@pytest.mark.parametrize("late_by", [None, 2.5, 6.0])
async def test_with_its_own_limit_a_booking_is_sent_once_however_late_it_is(
    tmp_path: Path, late_by: float | None
) -> None:
    ended = await book_without_an_answer(load_tools(in_a_hurry(tmp_path)), late_by=late_by)
    assert not ended.was_stopped
    assert "I'm still waiting" in ended.told
    assert ended.times_booked == 1


async def test_a_booking_that_is_refused_late_says_why(tmp_path: Path) -> None:
    """The second call waits for the first one, and gets its answer."""
    system = SlowRooms(EASY.system(), books_after=1.5)
    given = {"room": "R-99", "day": "2027-03-03", "start": "09:00", "end": "10:00", "title": "X"}
    tools = load_tools(in_a_hurry(tmp_path))
    first, second = await call_tools(tools, system, [("create_booking", given)] * 2)
    assert "I'm still waiting" in first.result
    assert second.failed and "There is no such room" in second.result


class SlowerAfterTheFirst(SlowRooms):
    """The calendar answers the first time at once, and then it takes its time."""

    looks = 0

    def bookings(self) -> Sequence[Booking]:
        self.looks += 1
        if self.looks > 1:
            time.sleep(1)
        return super().bookings()


async def test_while_a_booking_is_on_its_way_nobody_hears_that_nothing_was_changed(
    tmp_path: Path,
) -> None:
    """The second call can't even read the calendar. The booking arrives all the same."""
    hurried = edited(tmp_path, "hurried", "PATIENCE = 10.0", "PATIENCE = 0.2")
    system = SlowerAfterTheFirst(EASY.system(), books_after=1.5)
    given = {"room": "R-01", "day": "2027-03-03", "start": "09:00", "end": "10:00", "title": "X"}
    calls = await call_tools(load_tools(hurried), system, [("create_booking", given)] * 2)
    await system.settle()
    assert len(system.behind.made) == 1
    assert ["I'm still waiting" in call.result for call in calls] == [True, True]


async def test_while_a_booking_is_on_its_way_another_room_is_not_offered(tmp_path: Path) -> None:
    """The model comes back with another room, and that one is taken."""
    system = SlowRooms(MAIN.system(), books_after=1.5)
    given = {"day": "2027-03-03", "start": "10:00", "end": "11:00", "title": "X"}
    rooms = ("R-02", "R-01")  # a sales call has R-01
    tries = [("create_booking", {**given, "room": room}) for room in rooms]
    first, second = await call_tools(load_tools(in_a_hurry(tmp_path)), system, tries)
    assert "I'm still waiting" in first.result
    assert not second.failed and second.result == "Booked, in R-02."
    assert [b.room for b in system.behind.made] == ["R-02"]


async def test_a_question_that_is_too_slow_sends_no_booking(tmp_path: Path) -> None:
    system = SlowRooms(EASY.system(), seconds=1.5)
    given = {"room": "R-01", "day": "2027-03-03", "start": "09:00", "end": "10:00", "title": "X"}
    (asked,) = await call_tools(
        load_tools(in_a_hurry(tmp_path)), system, [("create_booking", given)]
    )
    assert asked.failed and "this call has changed nothing" in asked.result
    assert system.behind.made == []


async def test_the_last_limit_is_longer_than_the_tools_own() -> None:
    options = with_a_last_limit(ClaudeAgentOptions(env={"KEPT": "1"}))
    assert options.env == {"KEPT": "1", "MCP_TOOL_TIMEOUT": str(LAST_LIMIT_MS)}
    assert PATIENCE * 2 * 1000 < LAST_LIMIT_MS


async def test_a_tool_that_writes_must_not_promise_that_it_only_reads(tmp_path: Path) -> None:
    """Two bookings side by side both find the room free. One after the other, they don't."""
    marked = edited(
        tmp_path,
        "marked",
        "        NewBooking.model_json_schema(),\n    )",
        "        NewBooking.model_json_schema(),\n        annotations=ONLY_READS,\n    )",
    )
    titles = ("Interview", "Sales call")
    assert await book_side_by_side(load_tools(further(8)), titles) == 1
    assert await book_side_by_side(load_tools(marked), titles) == 2


def test_the_command_shows_both(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["further", "many-tools"]) == 0
    assert main(["further", "slow-tools"]) == 0
    printed = " ".join(capsys.readouterr().out.split())
    assert "searched, the vendor's names" in printed
    assert "a parking space, lunch, a locker" in printed
    assert "step 8, marked and in a thread 5" in printed
    assert "step 6, Claude Code's limit 1 3" in printed
    assert "step 8, its own limit 1 1" in printed

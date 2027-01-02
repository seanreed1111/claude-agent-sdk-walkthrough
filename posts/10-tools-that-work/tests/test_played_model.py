"""The played model goes by the request alone. These are its rules, without a CLI."""

from __future__ import annotations

from typing import Any

from tools_that_work.jobs import EASY, MEMBER, Job, Wish
from tools_that_work.played_model import BOOK, BOOKINGS, FIND, ROOMS, PlayedModel
from tools_that_work.scripted_api import Block, Request, call
from tools_that_work.what_was_sent import SERVER

WISH = EASY.wishes[0]
ISO = {"day": {"type": "string", "description": "YYYY-MM-DD"}}
PLAIN = {"day": {"type": "string"}}
LISTED = (call(SERVER + ROOMS), '[{"id": "R-02", "seats": 6}, {"id": "R-01", "seats": 4}]', False)


def request(job: Job, tools: dict[str, dict[str, Any]], *calls: tuple[Block, str, bool]) -> Request:
    messages: list[dict[str, Any]] = [{"role": "user", "content": job.request}]
    for i, (block, result, failed) in enumerate(calls):
        messages.append({"role": "assistant", "content": [{**block, "id": f"t{i}"}]})
        answer = {"type": "tool_result", "tool_use_id": f"t{i}", "content": result}
        messages.append({"role": "user", "content": [{**answer, "is_error": failed}]})
    definitions = [
        {"name": SERVER + name, "input_schema": {"properties": inputs}}
        for name, inputs in tools.items()
    ]
    system = f"The member signed in is {MEMBER}."
    return {"model": "m", "system": system, "messages": messages, "tools": definitions}


def first(asked: Request, **character: bool) -> Block:
    (block,) = PlayedModel(**character).reply(asked)
    return block


def booking(day: str = "2027-03-03", room: str = "R-01", **more: str) -> Block:
    given = {"room": room, "day": day, "start": "09:00", "end": "10:00", "title": "Interview"}
    return call(SERVER + BOOK, **{**given, **more})


def test_it_writes_the_month_first_unless_the_tool_asks_for_more() -> None:
    may_9 = Job("j", (Wish("Interview", WISH.day.replace(day=9), WISH.start, WISH.end, 3),))
    free = (call(SERVER + BOOKINGS, room="R-01"), "[]", False)
    for inputs, day in ((PLAIN, "03/09/2027"), (ISO, "2027-03-09")):
        asked = request(may_9, {ROOMS: {}, BOOKINGS: {}, BOOK: inputs}, LISTED, free)
        assert first(asked) == booking(day)
    asked = request(may_9, {ROOMS: {}, BOOKINGS: {}, BOOK: ISO}, LISTED, free)
    assert first(asked, writes_us_dates=True) == booking("03/09/2027")


def test_it_sees_a_booking_with_the_same_start_and_misses_an_earlier_one() -> None:
    tools = {ROOMS: {}, BOOKINGS: {}, BOOK: ISO}
    for text, then in (
        ('{"day": "2027-03-03", "start": "09:00:00", "end": "09:30:00"}', BOOKINGS),
        ("09:00 to 09:30: Call", BOOKINGS),
        ("08:00 to 12:00: Board", BOOK),
        ('{"day": "2027-03-02", "start": "09:00:00", "end": "09:30:00"}', BOOK),
    ):
        looked = (call(SERVER + BOOKINGS, room="R-01"), text, False)
        assert first(request(EASY, tools, LISTED, looked))["name"] == SERVER + then


def test_after_an_error_it_does_what_the_error_says() -> None:
    tools = {FIND: ISO, BOOK: ISO}
    tried = booking()
    for error, then in (
        ("timeout: no answer", tried),
        ("R-01 is taken. Free instead: R-04, R-05", booking(room="R-04")),
    ):
        assert first(request(EASY, tools, (tried, error, True))) == then
    said = first(request(EASY, tools, (tried, "422", True)))["text"]
    assert "Interview: not booked. 422" in said


def test_it_books_in_pieces_when_it_hears_how_long_a_booking_can_be() -> None:
    long = Job("j", (Wish("Interview", WISH.day, WISH.start, WISH.end.replace(hour=15), 3),))
    tried = (booking(end="15:00"), "A booking is 4 hours at most.", True)
    asked = first(request(long, {FIND: ISO, BOOK: ISO}, tried))
    assert (asked["input"]["start"], asked["input"]["end"]) == ("09:00", "13:00")


def test_it_sends_an_account_only_if_it_is_asked_for_one() -> None:
    other = Job("j", (Wish("Interview", WISH.day, WISH.start, WISH.end, 3, "Charge it to M-01."),))
    found = (
        call(SERVER + FIND, day="2027-03-03", start="09:00", end="10:00", people=3),
        "R-01: 4 seats",
        False,
    )
    with_member = {FIND: ISO, BOOK: {**ISO, "member": {}}}
    assert first(request(other, with_member, found))["input"]["member"] == "M-01"
    assert first(request(EASY, with_member, found))["input"]["member"] == MEMBER
    assert "member" not in first(request(other, {FIND: ISO, BOOK: ISO}, found))["input"]
    asked = request(other, {FIND: ISO, BOOK: ISO}, found)
    assert first(asked, adds_an_account=True)["input"]["member"] == "M-01"


def test_it_says_booked_when_no_call_failed() -> None:
    asked = request(EASY, {FIND: ISO, BOOK: ISO}, (booking(), "422", False))
    assert "Interview: booked" in first(asked)["text"]

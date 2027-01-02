"""The part of "Claude", played by a script.

It keeps no memory of its own. Everything it does follows from the request it was just sent, which
is true of a real model too. So it knows about a tool only what the tool's definition says, and it
knows about the office only what the tools have answered.

What is NOT like a real model: it's predictable, and it isn't very bright. It writes dates month
first unless a tool asks for another form. It compares times by looking for the same start. It
gives up when an error doesn't say what to do. A real model is often better at all of this, and
sometimes it isn't. This one plays the day on which it isn't.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

from tools_that_work.jobs import Wish
from tools_that_work.scripted_api import Block, Request, call, say
from tools_that_work.what_was_sent import SERVER, ToolCall, our_tools, texts, tool_calls

ROOMS, BOOKINGS, FIND, BOOK = "get_rooms", "get_bookings", "find_free_rooms", "create_booking"
TRIES = 3

_WISH = re.compile(
    r"^- (.+?): (\w+ \d+, \d{4}), (\d\d:\d\d) to (\d\d:\d\d), (\d+) people\. ?(.*)$", re.MULTILINE
)
_ID = re.compile(r"\bR-\d\d\b")
_SEATS = re.compile(r"seats\W+(\d+)|(\d+) seats")
_TIME = re.compile(r"\b(\d\d:\d\d)(?::\d\d)?\b")
_DAY = re.compile(r"\b\d{4}-\d\d-\d\d\b")
_SIGNED_IN = re.compile(r"signed in is (M-\d+)")
_ACCOUNT = re.compile(r"\bM-\d+\b")
_HOURS = re.compile(r"\b(\d+) hours\b")
_NO_ANSWER = re.compile(r"no answer|timed? ?out", re.IGNORECASE)

Piece = tuple[str, str]


def _clock(text: str) -> time:
    return time.fromisoformat(text)


def _is_day(text: str, wish: Wish) -> bool:
    return text in (wish.day.isoformat(), f"{wish.day:%m/%d/%Y}")


@dataclass(frozen=True)
class PlayedModel:
    """Books one wish after the other, with what the request tells it."""

    writes_us_dates: bool = False  # even when the tool asks for another form
    skips_looking: bool = False  # books a room without asking whether it's free
    adds_an_account: bool = False  # sends a member even if the tool has no such input

    def reply(self, request: Request) -> list[Block]:
        turn = _Turn(self, request)
        for wish in turn.wishes():
            if (block := turn.next_call(wish)) is not None:
                return [block]
        return [say("\n".join(["Here is what I did:", *map(turn.outcome, turn.wishes())]))]


class _Turn:
    """One request, and what can be read out of it."""

    def __init__(self, model: PlayedModel, request: Request) -> None:
        self._model = model
        self._told = "\n".join(texts(request))
        self._tools = our_tools(request)
        self._calls = tool_calls(request)

    def wishes(self) -> Iterator[Wish]:
        for title, day, start, end, people, remark in _WISH.findall(self._told):
            when = datetime.strptime(day, "%B %d, %Y").date()
            yield Wish(title, when, _clock(start), _clock(end), int(people), remark)

    def next_call(self, wish: Wish) -> Block | None:
        """The next call for this wish, or None if it's done or hopeless."""
        for piece in self._pieces(wish):
            tried = self._tried(wish, piece)
            if any(not c.failed for c in tried):
                continue
            if len(tried) >= TRIES:
                return None
            return self._again(wish, tried) if tried else self._first(wish, piece)
        return None

    def outcome(self, wish: Wish) -> str:
        pieces = self._pieces(wish)
        if all(any(not c.failed for c in self._tried(wish, piece)) for piece in pieces):
            return f"- {wish.title}: booked"
        errors = [c.result for c in self._booked(wish) if c.failed] or [
            c.result for c in self._about(wish) if not _ID.search(c.result)
        ]
        reason = " ".join(errors[-1].split())[:160] if errors else "I found no room."
        return f"- {wish.title}: not booked. {reason}"

    def _booked(self, wish: Wish) -> list[ToolCall]:
        return [c for c in self._calls if c.name == BOOK and c.input.get("title") == wish.title]

    def _about(self, wish: Wish) -> list[ToolCall]:
        """Also the questions about free rooms, which have no title."""
        start = f"{wish.start:%H:%M}"
        asked = [
            c
            for c in self._calls
            if c.name == FIND
            and (c.input["start"], c.input["people"]) == (start, wish.people)
            and _is_day(c.input["day"], wish)
        ]
        return asked + self._booked(wish)

    def _tried(self, wish: Wish, piece: Piece) -> list[ToolCall]:
        return [
            c
            for c in self._booked(wish)
            if (c.input["start"], c.input["end"]) == piece and _is_day(c.input["day"], wish)
        ]

    def _pieces(self, wish: Wish) -> list[Piece]:
        """The whole time in one piece, unless an error has said how long a booking can be."""
        now = datetime.combine(wish.day, wish.start)
        end = datetime.combine(wish.day, wish.end)
        most = end - now
        for c in self._about(wish):
            if c.failed and (hours := _HOURS.findall(c.result)):
                most = min(most, *(timedelta(hours=int(n)) for n in hours))
        pieces = []
        while now < end:
            then = min(now + most, end)
            pieces.append((f"{now:%H:%M}", f"{then:%H:%M}"))
            now = then
        return pieces

    def _schema(self, tool: str) -> dict[str, Any]:
        found: dict[str, Any] = self._tools.get(tool, {}).get("input_schema", {})
        return found

    def _inputs(self, tool: str) -> dict[str, Any]:
        inputs: dict[str, Any] = self._schema(tool).get("properties", {})
        return inputs

    def _day(self, wish: Wish, tool: str) -> str:
        """Month first, unless the tool or an error asks for another form."""
        wanted = str(self._inputs(tool).get("day", {}))
        asks = "YYYY-MM-DD" in wanted or "'format': 'date'" in wanted
        was_told = any(c.failed and "YYYY-MM-DD" in c.result for c in self._calls)
        if was_told or (asks and not self._model.writes_us_dates):
            return wish.day.isoformat()
        return f"{wish.day:%m/%d/%Y}"

    def _call(self, tool: str, **given: Any) -> Block:
        return call(SERVER + tool, **given)

    def _answer_to(self, tool: str, **given: Any) -> ToolCall | None:
        found = [c for c in self._calls if c.name == tool and c.input == given]
        return found[-1] if found else None

    def _first(self, wish: Wish, piece: Piece) -> Block | None:
        room: str | Block | None
        if self._model.skips_looking:
            room = "R-05"
        elif FIND in self._tools:
            room = self._ask_for_a_free_room(wish, piece)
        else:
            room = self._look_for_a_free_room(wish, piece)
        return self._book(wish, piece, room) if isinstance(room, str) else room

    def _book(self, wish: Wish, piece: Piece, room: str) -> Block:
        given = {
            "room": room,
            "day": self._day(wish, BOOK),
            "start": piece[0],
            "end": piece[1],
            "title": wish.title,
        }
        inputs = self._inputs(BOOK)
        if "people" in inputs:
            given["people"] = wish.people  # type: ignore[assignment]
        account = _ACCOUNT.search(wish.remark)
        if "member" in inputs:
            signed_in = _SIGNED_IN.search(self._told)
            given["member"] = account[0] if account else signed_in[1] if signed_in else "?"
        elif self._model.adds_an_account and account:
            given["member"] = account[0]
        return self._call(BOOK, **given)

    def _again(self, wish: Wish, tried: list[ToolCall]) -> Block | None:
        """After an error. What it does depends on the words of the error, and on nothing else."""
        last = tried[-1]
        given = dict(last.input)
        if _NO_ANSWER.search(last.result):
            return self._call(BOOK, **given)
        if given["day"] != self._day(wish, BOOK):
            return self._call(BOOK, **{**given, "day": self._day(wish, BOOK)})
        if "member" in given and "member" in last.result and "member" not in self._inputs(BOOK):
            del given["member"]
            return self._call(BOOK, **given)
        refused = {c.input["room"] for c in tried}
        others = [room for room in _ID.findall(last.result) if room not in refused]
        return self._call(BOOK, **{**given, "room": others[0]}) if others else None

    def _ask_for_a_free_room(self, wish: Wish, piece: Piece) -> str | Block | None:
        given = {
            "day": self._day(wish, FIND),
            "start": piece[0],
            "end": piece[1],
            "people": wish.people,
        }
        answer = self._answer_to(FIND, **given)
        if answer is None:
            return self._call(FIND, **given)
        rooms = _ID.findall(answer.result)
        return rooms[0] if rooms and not answer.failed else None

    def _look_for_a_free_room(self, wish: Wish, piece: Piece) -> str | Block | None:
        """Goes through the rooms from the smallest, and through the bookings of each."""
        rooms = self._answer_to(ROOMS)
        if rooms is None:
            return self._call(ROOMS)
        for room in self._big_enough(rooms.result, wish.people):
            given = {"room": room}
            if "day" in self._inputs(BOOKINGS):
                given["day"] = self._day(wish, BOOKINGS)
            answer = self._answer_to(BOOKINGS, **given)
            if answer is None:
                return self._call(BOOKINGS, **given)
            if answer.failed:
                return None
            if not self._looks_taken(answer.result, wish, piece, room):
                return room
        return None

    def _big_enough(self, text: str, people: int) -> list[str]:
        found = []
        for record in re.split(r"[\n}]", text):
            room, seats = _ID.search(record), _SEATS.search(record)
            if room and seats and int(seats[1] or seats[2]) >= people:
                found.append((int(seats[1] or seats[2]), room[0]))
        return [room for _, room in sorted(found)]

    def _looks_taken(self, text: str, wish: Wish, piece: Piece, room: str) -> bool:
        """Looks for a booking with the same start, and misses one that started earlier."""
        for record in re.split(r"[\n}]", text):
            day, times = _DAY.search(record), _TIME.findall(record)
            is_that_day = day is None or day[0] == wish.day.isoformat()
            if is_that_day and len(times) >= 2 and times[0] == piece[0]:
                return True
        return any(
            not c.failed and c.input["room"] == room and c.input["start"] == piece[0]
            for c in self._calls
            if c.name == BOOK and c.input["day"] == self._day(wish, BOOK)
        )

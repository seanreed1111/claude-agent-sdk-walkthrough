"""Step 8: the tools of step 6, for a booking system that is slow or doesn't answer."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date, time
from typing import Annotated, Any, Self

import anyio
from claude_agent_sdk import (
    ClaudeAgentOptions,
    McpSdkServerConfig,
    ToolAnnotations,
    create_sdk_mcp_server,
    tool,
)
from pydantic import AfterValidator, BaseModel, Field, ValidationError, model_validator

from tools_that_work.rooms import CLOSES, MAX_HOURS, OPENS, Booking, Refused, Room, RoomSystem

Result = dict[str, Any]
MOST = 5  # rooms in one answer. The model needs one
PATIENCE = 10.0  # seconds that one question to the booking system may take
LAST_LIMIT_MS = 30_000  # for a tool that has no limit of its own. Longer than any that has one
ONLY_READS = ToolAnnotations(readOnlyHint=True)  # a promise, and nobody checks it


# What to do about each refusal. The system itself only says 422.
ADVICE = {
    "no_such_room": "There is no such room. find_free_rooms gives you the ids.",
    "too_long": f"A booking is {MAX_HOURS} hours at most. Make several, one after the other.",
    "closed": f"The office is open from {OPENS:%H:%M} to {CLOSES:%H:%M}. Ask for another time.",
}

NOT_YET = (
    "No answer yet. I've sent it once, and I'm still waiting. Send the same call again to hear "
    "more. If it's still open after that, tell the person to look in the calendar."
)
NO_ANSWER = "No answer, so it may be booked or not. Send the same call again, and I'll look first."
NOT_NOW = (
    "The booking system didn't answer, and this call has changed nothing. Ask once more, and if "
    "that fails too, tell the person to try later."
)
logger = logging.getLogger(__name__)


def _text(text: str, *, is_error: bool = False) -> Result:
    return {"content": [{"type": "text", "text": text}], "is_error": is_error}


def _broken() -> Result:
    """For everything that nobody expected. The cause goes into the log, and not to the model."""
    logger.exception("a tool failed")
    return _text(
        "Something broke in the booking system. Tell the person to check this in the calendar.",
        is_error=True,
    )


def _not_valid(error: ValidationError, inputs: type[BaseModel]) -> Result:
    """Names each wrong input, and says what it should look like."""
    lines = []
    for problem in error.errors():
        if not problem["loc"]:  # about several inputs together, as in When
            lines.append(problem["msg"].removeprefix("Value error, "))
            continue
        name = str(problem["loc"][0])
        wanted = inputs.model_fields[name].description if name in inputs.model_fields else None
        lines.append(f"{name}: I can't use {problem['input']!r}. {wanted or problem['msg']}")
    return _text("\n".join(lines), is_error=True)


def _without_zone(clock: time) -> time:
    """A model may send 09:00:00Z. The office has one clock, so don't guess what it means."""
    if clock.tzinfo is not None:
        raise ValueError("a time zone isn't needed")
    return clock


Clock = Annotated[time, AfterValidator(_without_zone)]


class When(BaseModel):
    day: date = Field(description="YYYY-MM-DD, like 2027-03-31")
    start: Clock = Field(description="HH:MM on a 24-hour clock, like 09:00")
    end: Clock = Field(description="HH:MM on a 24-hour clock, like 17:30")

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> Self:
        if self.end <= self.start:
            raise ValueError("'end' has to be later than 'start'")
        return self


class Need(When):
    people: int = Field(ge=1, description="How many seats are needed")


class NewBooking(When):
    room: str = Field(description="The room's id from find_free_rooms, like R-07")
    title: str = Field(description="What it's for, in the person's words")


class TooSlow(Exception):
    """A question took too long. Nothing was sent that changes anything."""


def with_a_last_limit(
    options: ClaudeAgentOptions, milliseconds: int = LAST_LIMIT_MS
) -> ClaudeAgentOptions:
    """Claude Code's own limit for a call. Without it, a call may take more than a day."""
    return replace(options, env={**options.env, "MCP_TOOL_TIMEOUT": str(milliseconds)})


def rooms_server(system: RoomSystem, member: str) -> McpSdkServerConfig:
    """The tools for one run. ``member`` is the person who is signed in."""

    async def in_a_thread[T](ask: Callable[[], T]) -> T:
        """The system's client blocks until it has an answer. Here it blocks nobody else."""
        with anyio.move_on_after(PATIENCE):
            return await anyio.to_thread.run_sync(ask, abandon_on_cancel=True)
        raise TooSlow

    on_its_way: dict[Booking, asyncio.Task[Booking]] = {}  # sent, and not answered yet

    async def send(booking: Booking) -> Booking:
        await system.book(booking)
        return booking

    async def book_once(booking: Booking) -> Booking | None:
        """Sends the booking, or goes on waiting for the one that was sent. None: no answer yet."""
        wish = replace(booking, room="")
        sent = on_its_way.get(wish) or asyncio.create_task(send(booking))
        on_its_way[wish] = sent
        answered, _ = await asyncio.wait({sent}, timeout=PATIENCE)  # doesn't cancel it
        if not answered:
            return None
        del on_its_way[wish]
        return sent.result()  # or raises what the booking system raised

    def _never_possible(need: Need) -> str | None:
        """Say it here, before the model has picked a room that it can't book."""
        largest = max(room.seats for room in system.rooms())
        if need.people > largest:
            return f"The largest room has {largest} seats."
        if need.start < OPENS or need.end > CLOSES:
            return ADVICE["closed"]
        wish = Booking("", need.day, need.start, need.end, "", "")
        return ADVICE["too_long"] if wish.hours > MAX_HOURS else None

    def free_rooms(day: date, start: time, end: time, people: int) -> list[Room]:
        """The rooms that are big enough and free all the time, the smallest first."""
        wish = Booking("", day, start, end, "", "")
        taken = {b.room for b in system.bookings() if replace(wish, room=b.room).overlaps(b)}
        fitting = [r for r in system.rooms() if r.seats >= people and r.id not in taken]
        return sorted(fitting, key=lambda room: room.seats)

    def others_like(booking: Booking) -> list[Room]:
        """Free rooms for the same time with at least as many seats."""
        seats = next(room.seats for room in system.rooms() if room.id == booking.room)
        return free_rooms(booking.day, booking.start, booking.end, seats)

    def is_same(one: Booking, other: Booking) -> bool:
        """The same wish, whatever the room. After a lost answer the model may pick another."""
        return replace(one, room="") == replace(other, room="")

    @tool(
        "find_free_rooms",
        "Find the rooms that are free for all of this time and have enough seats. "
        "The smallest comes first. Use it before create_booking.",
        Need.model_json_schema(),
        annotations=ONLY_READS,
    )
    async def find_free_rooms(given: dict[str, Any]) -> Result:
        try:
            need = Need.model_validate(given)
            if reason := await in_a_thread(lambda: _never_possible(need)):
                return _text(reason, is_error=True)
            found = await in_a_thread(lambda: free_rooms(**need.model_dump()))
        except ValidationError as exc:
            return _not_valid(exc, Need)
        except TooSlow:
            return _text(NOT_NOW, is_error=True)
        except Exception:
            return _broken()
        if not found:
            return _text("No room is free for all of this time. Ask for another time.")
        lines = [f"{room.id}: {room.seats} seats" for room in found[:MOST]]
        if len(found) > MOST:
            lines.append(f"and {len(found) - MOST} larger ones")
        return _text("\n".join(lines))

    @tool(
        "create_booking",
        "Book a room that find_free_rooms has found. The member who is signed in pays.",
        NewBooking.model_json_schema(),
    )
    async def create_booking(given: dict[str, Any]) -> Result:
        is_sent = False
        try:
            wanted = NewBooking.model_validate(given)  # the schema alone doesn't check dates
            booking = Booking(**wanted.model_dump(), member=member)  # from the program
            is_sent = replace(booking, room="") in on_its_way  # by an earlier call
            bookings = await in_a_thread(system.bookings)
            if done := next((b for b in bookings if is_same(b, booking)), None):
                return _text(f"This is booked already, in {done.room}. Nothing more to do.")
            if not is_sent and any(booking.overlaps(other) for other in bookings):
                others = (await in_a_thread(lambda: others_like(booking)))[:MOST]
                names = ", ".join(room.id for room in others) or "none"
                return _text(f"{booking.room} is taken. Free instead: {names}", is_error=True)
            booked = await book_once(booking)
            if booked is None:
                return _text(NOT_YET, is_error=True)
        except ValidationError as exc:
            return _not_valid(exc, NewBooking)
        except Refused as exc:
            return _text(ADVICE.get(exc.code, f"Refused: {exc.code}"), is_error=True)
        except TooSlow:  # the calendar. An earlier call's booking may still arrive
            return _text(NOT_YET if is_sent else NOT_NOW, is_error=True)
        except TimeoutError:  # the system's own
            return _text(NO_ANSWER, is_error=True)
        except Exception:
            return _broken()
        return _text(f"Booked, in {booked.room}.")

    return create_sdk_mcp_server("rooms", tools=[find_free_rooms, create_booking])

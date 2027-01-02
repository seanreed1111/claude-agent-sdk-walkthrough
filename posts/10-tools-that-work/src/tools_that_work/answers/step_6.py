"""Step 6, the finished tools: who pays isn't up to the model."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, time
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool
from pydantic import BaseModel, Field, ValidationError

from tools_that_work.rooms import CLOSES, MAX_HOURS, OPENS, Booking, Refused, Room, RoomSystem

Result = dict[str, Any]
MOST = 5  # rooms in one answer. The model needs one


# What to do about each refusal. The system itself only says 422.
ADVICE = {
    "no_such_room": "There is no such room. find_free_rooms gives you the ids.",
    "too_long": f"A booking is {MAX_HOURS} hours at most. Make several, one after the other.",
    "closed": f"The office is open from {OPENS:%H:%M} to {CLOSES:%H:%M}. Ask for another time.",
}

NO_ANSWER = "No answer, so it may be booked or not. Send the same call again. It can't book twice."


def _text(text: str, *, is_error: bool = False) -> Result:
    return {"content": [{"type": "text", "text": text}], "is_error": is_error}


def _not_valid(error: ValidationError, inputs: type[BaseModel]) -> Result:
    """Names each wrong input, and says what it should look like."""
    lines = []
    for problem in error.errors():
        name = str(problem["loc"][0])
        wanted = inputs.model_fields[name].description if name in inputs.model_fields else None
        lines.append(f"{name}: I can't use {problem['input']!r}. {wanted or problem['msg']}")
    return _text("\n".join(lines), is_error=True)


class Need(BaseModel):
    day: date = Field(description="YYYY-MM-DD, like 2027-03-31")
    start: time = Field(description="HH:MM on a 24-hour clock, like 09:00")
    end: time = Field(description="HH:MM on a 24-hour clock, like 17:30")
    people: int = Field(ge=1, description="How many seats are needed")


class NewBooking(BaseModel):
    """What the model has to send. It sees the types and the descriptions."""

    room: str = Field(description="The room's id from find_free_rooms, like R-07")
    day: date = Field(description="YYYY-MM-DD, like 2027-03-31")
    start: time = Field(description="HH:MM on a 24-hour clock, like 09:00")
    end: time = Field(description="HH:MM on a 24-hour clock, like 17:30")
    title: str = Field(description="What it's for, in the person's words")


def rooms_server(system: RoomSystem, member: str) -> McpSdkServerConfig:
    """The tools for one run. ``member`` is the person who is signed in."""

    def free_rooms(day: date, start: time, end: time, people: int) -> list[Room]:
        """The rooms that are big enough and free all the time, the smallest first."""
        wish = Booking("", day, start, end, "", "")
        taken = {b.room for b in system.bookings() if replace(wish, room=b.room).overlaps(b)}
        fitting = [r for r in system.rooms() if r.seats >= people and r.id not in taken]
        return sorted(fitting, key=lambda room: room.seats)

    def is_same(one: Booking, other: Booking) -> bool:
        """The same wish, whatever the room. After a lost answer the model may pick another."""
        return replace(one, room="") == replace(other, room="")

    @tool(
        "find_free_rooms",
        "Find the rooms that are free for all of this time and have enough seats. "
        "The smallest comes first. Use it before create_booking.",
        Need.model_json_schema(),
    )
    async def find_free_rooms(given: dict[str, Any]) -> Result:
        try:
            need = Need.model_validate(given)
        except ValidationError as exc:
            return _not_valid(exc, Need)
        found = free_rooms(**need.model_dump())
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
        try:
            wanted = NewBooking.model_validate(given)  # the schema alone doesn't check dates
            booking = Booking(**wanted.model_dump(), member=member)  # from the program
            if done := next((b for b in system.bookings() if is_same(b, booking)), None):
                return _text(f"This is booked already, in {done.room}. Nothing more to do.")
            if any(booking.overlaps(other) for other in system.bookings()):
                seats = next(r.seats for r in system.rooms() if r.id == booking.room)
                others = free_rooms(booking.day, booking.start, booking.end, seats)[:MOST]
                names = ", ".join(room.id for room in others) or "none"
                return _text(f"{booking.room} is taken. Free instead: {names}", is_error=True)
            await system.book(booking)
        except ValidationError as exc:
            return _not_valid(exc, NewBooking)
        except Refused as exc:
            return _text(ADVICE.get(exc.code, f"Refused: {exc.code}"), is_error=True)
        except TimeoutError:
            return _text(NO_ANSWER, is_error=True)
        return _text("OK")

    return create_sdk_mcp_server("rooms", tools=[find_free_rooms, create_booking])

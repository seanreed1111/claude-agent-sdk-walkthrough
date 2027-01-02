"""Step 3: an answer holds what was asked for, and little else."""

from __future__ import annotations

from datetime import date, time
from typing import Annotated, Any

from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool
from pydantic import AfterValidator, BaseModel, Field, ValidationError

from tools_that_work.rooms import CLOSES, MAX_HOURS, OPENS, Booking, Refused, RoomSystem

Result = dict[str, Any]


# What to do about each refusal. The system itself only says 422.
ADVICE = {
    "no_such_room": "There is no such room. get_rooms lists them all.",
    "too_long": f"A booking is {MAX_HOURS} hours at most. Make several, one after the other.",
    "closed": f"The office is open from {OPENS:%H:%M} to {CLOSES:%H:%M}. Ask for another time.",
}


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


def _without_zone(clock: time) -> time:
    """A model may send 09:00:00Z. The office has one clock, so don't guess what it means."""
    if clock.tzinfo is not None:
        raise ValueError("a time zone isn't needed")
    return clock


Clock = Annotated[time, AfterValidator(_without_zone)]


class RoomAndDay(BaseModel):
    room: str = Field(description="The room's id from get_rooms, like R-07")
    day: date = Field(description="YYYY-MM-DD, like 2027-03-31")


class NewBooking(BaseModel):
    room: str = Field(description="The room's id from get_rooms, like R-07")
    day: date = Field(description="YYYY-MM-DD, like 2027-03-31")
    start: Clock = Field(description="HH:MM on a 24-hour clock, like 09:00")
    end: Clock = Field(description="HH:MM on a 24-hour clock, like 17:30")
    title: str = Field(description="What it's for, in the person's words")
    member: str = Field(description="The member who pays, like M-17")


def rooms_server(system: RoomSystem, member: str) -> McpSdkServerConfig:
    """The tools for one run. ``member`` is the person who is signed in."""

    @tool("get_rooms", "List all rooms, with their number of seats.", {})
    async def get_rooms(_: dict[str, Any]) -> Result:
        return _text("\n".join(f"{room.id}: {room.seats} seats" for room in system.rooms()))

    @tool(
        "get_bookings", "List the bookings of one room on one day.", RoomAndDay.model_json_schema()
    )
    async def get_bookings(given: dict[str, Any]) -> Result:
        try:
            asked = RoomAndDay.model_validate(given)
        except ValidationError as exc:
            return _not_valid(exc, RoomAndDay)
        if asked.room not in {room.id for room in system.rooms()}:
            return _text(ADVICE["no_such_room"], is_error=True)
        found = [b for b in system.bookings() if (b.room, b.day) == (asked.room, asked.day)]
        found.sort(key=lambda booking: booking.start)
        lines = [f"{b.start:%H:%M} to {b.end:%H:%M}: {b.title}" for b in found]
        return _text("\n".join(lines) or f"{asked.room} has no bookings on {asked.day}.")

    @tool(
        "create_booking",
        "Book a room for one day. It doesn't check whether the room is free.",
        NewBooking.model_json_schema(),
    )
    async def create_booking(given: dict[str, Any]) -> Result:
        try:
            wanted = NewBooking.model_validate(given)  # the schema alone doesn't check dates
            await system.book(Booking(**wanted.model_dump()))
        except ValidationError as exc:
            return _not_valid(exc, NewBooking)
        except Refused as exc:
            return _text(ADVICE.get(exc.code, f"Refused: {exc.code}"), is_error=True)
        return _text("OK")

    return create_sdk_mcp_server("rooms", tools=[get_rooms, get_bookings, create_booking])

"""Step 1: each input says what it wants, and takes nothing else."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, time
from typing import Annotated, Any

from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool
from pydantic import AfterValidator, BaseModel, Field

from tools_that_work.rooms import Booking, RoomSystem

Result = dict[str, Any]


def _text(text: str) -> Result:
    return {"content": [{"type": "text", "text": text}]}


def _without_zone(clock: time) -> time:
    """A model may send 09:00:00Z. The office has one clock, so don't guess what it means."""
    if clock.tzinfo is not None:
        raise ValueError("a time zone isn't needed")
    return clock


Clock = Annotated[time, AfterValidator(_without_zone)]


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
        return _text(json.dumps([asdict(room) for room in system.rooms()]))

    @tool("get_bookings", "List all bookings of one room.", {"room": str})
    async def get_bookings(given: dict[str, Any]) -> Result:
        found = [asdict(b) for b in system.bookings() if b.room == given["room"]]
        return _text(json.dumps(found, default=str))

    @tool(
        "create_booking",
        "Book a room for one day. It doesn't check whether the room is free.",
        NewBooking.model_json_schema(),
    )
    async def create_booking(given: dict[str, Any]) -> Result:
        wanted = NewBooking.model_validate(given)  # the schema alone doesn't check dates
        await system.book(Booking(**wanted.model_dump()))
        return _text("OK")

    return create_sdk_mcp_server("rooms", tools=[get_rooms, get_bookings, create_booking])

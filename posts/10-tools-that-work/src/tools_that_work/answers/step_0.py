"""Three tools for a booking system, one for each thing that it can do. They all work."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, datetime, time
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool

from tools_that_work.rooms import Booking, RoomSystem

Result = dict[str, Any]


def _text(text: str) -> Result:
    return {"content": [{"type": "text", "text": text}]}


def _parse_day(text: str) -> date:
    """People write dates in many ways, so take what comes."""
    try:
        return date.fromisoformat(text)
    except ValueError:
        return datetime.strptime(text, "%d/%m/%Y").date()


def rooms_server(system: RoomSystem, member: str) -> McpSdkServerConfig:
    """The tools for one run. ``member`` is the person who is signed in."""

    @tool("get_rooms", "Get rooms", {})
    async def get_rooms(_: dict[str, Any]) -> Result:
        return _text(json.dumps([asdict(room) for room in system.rooms()]))

    @tool("get_bookings", "Get bookings", {"room": str})
    async def get_bookings(given: dict[str, Any]) -> Result:
        found = [asdict(b) for b in system.bookings() if b.room == given["room"]]
        return _text(json.dumps(found, default=str))

    @tool(
        "create_booking",
        "Create booking",
        {"room": str, "day": str, "start": str, "end": str, "title": str, "member": str},
    )
    async def create_booking(given: dict[str, Any]) -> Result:
        booking = Booking(
            room=given["room"],
            day=_parse_day(given["day"]),
            start=time.fromisoformat(given["start"]),
            end=time.fromisoformat(given["end"]),
            title=given["title"],
            member=given["member"],
        )
        await system.book(booking)
        return _text("OK")

    return create_sdk_mcp_server("rooms", tools=[get_rooms, get_bookings, create_booking])

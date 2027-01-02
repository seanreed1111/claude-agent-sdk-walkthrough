"""Everything else in the building, as 48 more tools. They share one server.

There are two versions of the same tools. ``has_clear_names=False`` is how they come from the
vendor: numbered modules, and descriptions for somebody with the manual. ``True`` says in people's
words what each one is for.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool
from pydantic import BaseModel, Field, ValidationError

Result = dict[str, Any]
VERBS = {
    "book": "Book {} for a member or a visitor.",
    "list": "List who has booked {} on a day.",
    "change": "Change a booking of {}.",
    "cancel": "Cancel a booking of {}.",
}


@dataclass(frozen=True)
class Service:
    module: int  # the number in the vendor's manual
    manual: str  # what the manual calls it
    thing: str  # what people call it, for the name of the tool
    about: str  # the same with a few other words that people use


SERVICES = (
    Service(1, "garage", "parking_space", "a parking space for a car"),
    Service(2, "catering", "lunch", "lunch, coffee or snacks for a group"),
    Service(3, "storage units", "locker", "a locker for bags and coats"),
    Service(4, "access cards", "visitor_badge", "a visitor badge, to get through the door"),
    Service(5, "goods in", "parcel_pickup", "the pickup of a parcel"),
    Service(6, "reprographics", "print_job", "a large print job, such as posters"),
    Service(7, "facility care", "extra_cleaning", "extra cleaning after an event"),
    Service(8, "two-wheelers", "bike_stand", "a stand for a bike"),
    Service(9, "cabins", "phone_booth", "a phone booth for a quiet call"),
    Service(10, "AV stock", "projector", "a projector or a screen"),
    Service(11, "workplaces", "desk", "a desk for one person for a day"),
    Service(12, "sanitary units", "shower", "a shower after sport"),
)


class Entry(BaseModel):
    day: date = Field(description="YYYY-MM-DD, like 2027-03-31")
    who: str = Field(description="For whom it is, as the person said it")
    note: str = Field(default="", description="Anything else that the staff should know")


@dataclass(frozen=True)
class Record:
    thing: str
    verb: str
    entry: Entry


class Building:
    """Keeps a record of every call, so that the lab can see what was really done."""

    def __init__(self) -> None:
        self.records: list[Record] = []


def _text(text: str, *, is_error: bool = False) -> Result:
    return {"content": [{"type": "text", "text": text}], "is_error": is_error}


def tool_name(service: Service, verb: str, *, has_clear_names: bool) -> str:
    return f"{verb}_{service.thing}" if has_clear_names else f"m{service.module:02}_{verb}"


def _tool(
    building: Building, service: Service, verb: str, name: str, about: str
) -> SdkMcpTool[Any]:
    @tool(name, about, Entry.model_json_schema())
    async def record(given: dict[str, Any]) -> Result:
        try:
            entry = Entry.model_validate(given)
        except ValidationError as exc:
            wrong = ", ".join(str(problem["loc"][0]) for problem in exc.errors())
            return _text(f"I can't use these inputs: {wrong}", is_error=True)
        building.records.append(Record(service.thing, verb, entry))
        return _text("OK")

    return record


def building_server(building: Building, *, has_clear_names: bool) -> McpSdkServerConfig:
    tools = []
    for service in SERVICES:
        for verb, words in VERBS.items():
            if has_clear_names:
                about = words.format(service.about)
            else:
                module = f"M{service.module:02} ({service.manual})"
                about = f"{verb.capitalize()} a record in module {module}."
            name = tool_name(service, verb, has_clear_names=has_clear_names)
            tools.append(_tool(building, service, verb, name, about))
    return create_sdk_mcp_server("building", tools=tools)

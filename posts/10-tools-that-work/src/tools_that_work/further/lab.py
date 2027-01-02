"""Plays steps 7 and 8. The room jobs still go through ``tools_that_work.lab``."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import anyio
from claude_agent_sdk import ClaudeAgentOptions, McpSdkServerConfig

from tools_that_work.agent import MakeServer, agent_options, run_agent
from tools_that_work.config import Settings
from tools_that_work.further.building import SERVICES, Building, Service, building_server
from tools_that_work.further.slow_rooms import SlowRooms
from tools_that_work.jobs import EASY, MEMBER
from tools_that_work.lab import Lab
from tools_that_work.played_model import PlayedModel
from tools_that_work.scripted_api import Block, Request, ScriptedModel, call, say
from tools_that_work.what_was_sent import SERVER, ToolCall, texts, tool_calls

BUILDING = "mcp__building__"
Change = Callable[[ClaudeAgentOptions], ClaudeAgentOptions]

ERRANDS = ("a parking space", "lunch", "a locker")  # by what people call them
VISIT = f"""A visitor comes on March 3, 2027. Please take care of these:
- {EASY.wishes[0].line()}
{"\n".join(f"+ {errand}" for errand in ERRANDS)}"""
NO_SUCH_TOOL = "I have no tool for that."

_ERRAND = re.compile(r"^\+ (.+)$", re.MULTILINE)
_SMALL_WORDS = {"a", "an", "the", "for", "of", "or", "in", "on", "to", "and", "who", "has"}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower())) - _SMALL_WORDS


@dataclass(frozen=True)
class Found:
    """What a search came back with."""

    asked: str
    tools: tuple[str, ...]


def searches(request: Request) -> list[Found]:
    """The searches so far. A result names the tools, and the next request has them in full."""
    asked: dict[str, str] = {}
    found = []
    for message in request["messages"]:
        for block in message["content"] if isinstance(message["content"], list) else ():
            if block["type"] == "tool_use" and block["name"] == "ToolSearch":
                asked[block["id"]] = block["input"]["query"]
            elif block["type"] == "tool_result" and block["tool_use_id"] in asked:
                content = block["content"] if isinstance(block["content"], list) else []
                names = tuple(p["tool_name"] for p in content if p["type"] == "tool_reference")
                found.append(Found(asked[block["tool_use_id"]], names))
    return found


def in_full(request: Request) -> dict[str, dict[str, Any]]:
    """The tools whose description and inputs the model can read in this request."""
    looked_up = {name for found in searches(request) for name in found.tools}
    return {
        tool["name"]: tool
        for tool in request.get("tools", [])
        if not tool.get("defer_loading") or tool["name"] in looked_up
    }


@dataclass(frozen=True)
class VisitModel:
    """Books the room like the model of the lesson, and then does the errands.

    It knows what the words in the manual mean, as a real model does. A search doesn't: it only
    compares words. This model searches once, with the words that the person used.
    """

    def reply(self, request: Request) -> list[Block]:
        blocks = PlayedModel().reply(request)
        if blocks[0]["type"] == "tool_use":
            return blocks
        outcomes = []
        for errand in _ERRAND.findall("\n".join(texts(request))):
            step = self._next(request, errand)
            if isinstance(step, dict):
                return [step]
            outcomes.append(f"- {errand}: {step}")
        return [say("\n".join([blocks[0]["text"], *outcomes]))]

    def _next(self, request: Request, errand: str) -> Block | str:
        """The next call for this errand, or how it ended."""
        for done in tool_calls(request):
            if done.input.get("note") == errand:
                return "not done" if done.failed else "done"
        service = next(s for s in SERVICES if _words(errand) <= _words(s.about))
        if tool := self._fitting(request, service):
            return call(tool, day="2027-03-03", who="the visitor", note=errand)
        told = re.search(rf"(m\d\d)\S* is for {re.escape(errand)}", "\n".join(texts(request)))
        query = f"select:{BUILDING}{told[1]}_book" if told else errand
        if any(found.asked == query for found in searches(request)):
            return NO_SUCH_TOOL
        return call("ToolSearch", query=query)

    def _fitting(self, request: Request, service: Service) -> str | None:
        means = _words(service.about), _words(service.manual)
        for name, tool in in_full(request).items():
            said = _words(tool["description"])
            if name.startswith(BUILDING) and "book" in said and any(m <= said for m in means):
                return name
        return None


@dataclass(frozen=True)
class Visit:
    answer: str
    building: Building
    requests: Sequence[Request]

    @property
    def missing(self) -> list[str]:
        """Errands that the building has no record of."""
        done = {record.entry.note for record in self.building.records if record.verb == "book"}
        return [errand for errand in ERRANDS if errand not in done]

    @property
    def sent_first(self) -> int:
        """Characters of tool definitions and names, before the model has done anything."""
        first = self.requests[0]
        shown = [t for t in first["tools"] if not t.get("defer_loading")]
        lines = "\n".join(texts(first)).splitlines()
        names = [line for line in lines if line.startswith("mcp__")]
        return len(json.dumps(shown)) + len("\n".join(names))

    @property
    def sent_in_all(self) -> int:
        """Characters of tool definitions in all requests together."""
        return sum(len(json.dumps(list(in_full(request).values()))) for request in self.requests)


async def _run(
    options: ClaudeAgentOptions, model: ScriptedModel, request: str
) -> tuple[str, Sequence[Request]]:
    with Lab(model) as lab:
        report = await run_agent(lab.seal(options), request)
        if lab.api.crashes:
            raise lab.api.crashes[0]
        return report.answer, tuple(lab.api.requests)


AddTools = Callable[
    [ClaudeAgentOptions, McpSdkServerConfig, McpSdkServerConfig], ClaudeAgentOptions
]


def all_in_full(
    options: ClaudeAgentOptions, rooms: McpSdkServerConfig, building: McpSdkServerConfig
) -> ClaudeAgentOptions:
    """What you get if you only add the second server to the agent of the lesson."""
    return replace(
        options,
        mcp_servers={"rooms": rooms, "building": building},
        allowed_tools=["mcp__rooms", "mcp__building"],
    )


async def play_visit(
    make_server: MakeServer,
    add: AddTools,
    *,
    has_clear_names: bool,
    prompt: str = "",
) -> Visit:
    building = Building()
    rooms = make_server(EASY.system(), MEMBER)
    options = agent_options(rooms, MEMBER, Settings.model_construct())
    options = add(options, rooms, building_server(building, has_clear_names=has_clear_names))
    options = replace(options, system_prompt=f"{options.system_prompt} {prompt}".strip())
    answer, requests = await _run(options, VisitModel(), VISIT)
    return Visit(answer, building, requests)


@dataclass
class _Searches:
    """A model that makes these searches, and nothing else."""

    queries: Sequence[str]
    made: int = 0

    def reply(self, request: Request) -> list[Block]:
        self.made += 1
        if self.made > len(self.queries):
            return [say("done")]
        return [call("ToolSearch", query=self.queries[self.made - 1])]


async def find_tools(server: McpSdkServerConfig, *queries: str) -> dict[str, list[str]]:
    """What Claude Code's own search finds for these words. No real model is needed for that."""
    options = agent_options(server, MEMBER, Settings.model_construct())
    options = replace(options, tools=["ToolSearch"], mcp_servers={"yours": server})
    _, requests = await _run(options, _Searches(queries), "go")
    return {
        found.asked: [name.removeprefix("mcp__yours__") for name in found.tools]
        for found in searches(requests[-1])
    }


WEEK = tuple(f"2027-03-{day:02}" for day in range(1, 6))


@dataclass
class _AllAtOnce:
    """Makes all its calls in one reply, as a real model can."""

    calls: Sequence[Block]
    made: int = 0

    def reply(self, request: Request) -> list[Block]:
        self.made += 1
        return list(self.calls) if self.made == 1 else [say("done")]


@dataclass(frozen=True)
class Week:
    most_at_once: int
    seconds: float
    calls: Sequence[ToolCall]


async def ask_for_a_week(make_server: MakeServer, seconds: float) -> Week:
    """Five questions at once, to a system that takes ``seconds`` for each."""
    system = SlowRooms(EASY.system(), seconds)
    options = agent_options(make_server(system, MEMBER), MEMBER, Settings.model_construct())
    given = {"start": "09:00", "end": "10:00", "people": 12}
    asks = [call(f"{SERVER}find_free_rooms", day=day, **given) for day in WEEK]
    model = _TimesTheCalls(_AllAtOnce(asks))
    _, requests = await _run(options, model, "Which days is a room for 12 free at 9?")
    return Week(system.most_at_once, model.between, tool_calls(requests[-1]))


@dataclass
class _TimesTheCalls:
    """Measures from the reply with the calls to the request with their results."""

    model: ScriptedModel
    replied: float = 0.0
    between: float = 0.0

    def reply(self, request: Request) -> Any:
        if self.replied and not self.between:
            self.between = time.monotonic() - self.replied
        reply = self.model.reply(request)
        self.replied = time.monotonic()
        return reply


async def call_tools(
    make_server: MakeServer, system: SlowRooms, calls: Sequence[tuple[str, dict[str, Any]]]
) -> list[ToolCall]:
    """Makes these calls in one reply, and returns what a model would have read."""
    options = agent_options(make_server(system, MEMBER), MEMBER, Settings.model_construct())
    model = _AllAtOnce([call(SERVER + name, **given) for name, given in calls])
    _, requests = await _run(options, model, "go")
    return tool_calls(requests[-1])


async def book_side_by_side(make_server: MakeServer, titles: Sequence[str]) -> int:
    """Asks for the same room and time under each title, in one reply. Returns how many got it."""
    system = SlowRooms(EASY.system(), seconds=0.2)
    given = {"room": "R-07", "day": WEEK[0], "start": "09:00", "end": "10:00"}
    await call_tools(
        make_server, system, [("create_booking", {**given, "title": title}) for title in titles]
    )
    return len(system.behind.made)


@dataclass(frozen=True)
class Hanging:
    """A booking that is made, and whose answer is late or never comes."""

    was_stopped: bool  # by the lab, because nothing happened any more
    told: str  # what the model read about the first call
    times_booked: int


async def book_without_an_answer(
    make_server: MakeServer,
    *,
    late_by: float | None = None,
    change: Change | None = None,
    stop_after: float = 30.0,
) -> Hanging:
    """One booking. Its answer comes ``late_by`` seconds later, and so does the booking itself.

    Without ``late_by``, the room is booked at once, and the answer never comes.
    """
    system = SlowRooms(EASY.system(), books_after=late_by or 0.0, never_answers=late_by is None)
    options = agent_options(make_server(system, MEMBER), MEMBER, Settings.model_construct())
    with Lab(PlayedModel()) as lab:
        with anyio.move_on_after(stop_after) as limit:
            await run_agent(lab.seal(change(options) if change else options), EASY.request)
        await system.settle()
        calls = tool_calls(lab.api.requests[-1])
    booked = [c for c in calls if c.name == "create_booking"]
    # When the lab stops the run, Claude Code still answers the open call. That isn't part of it.
    told = booked[0].result if booked and not limit.cancelled_caught else ""
    return Hanging(limit.cancelled_caught, told, len(system.behind.made))

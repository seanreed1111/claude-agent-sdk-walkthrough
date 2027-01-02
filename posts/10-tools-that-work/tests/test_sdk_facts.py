"""What the SDK and its CLI do with tools by themselves. Run this first after raising the pin.

The lesson relies on each of these. They were found out by trying, with claude-agent-sdk 0.2.205,
which bundles Claude Code CLI 2.1.358. None of them uses the lesson's own tools.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import date
from datetime import time as clock_time
from typing import Annotated, Any, Literal

import anyio
import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    SdkMcpTool,
    ToolAnnotations,
    create_sdk_mcp_server,
    tool,
)
from pydantic import BaseModel, Field

from tools_that_work.lab import Lab
from tools_that_work.scripted_api import Block, Request, call, say
from tools_that_work.what_was_sent import SERVER, ToolCall, our_tools, tool_calls

pytestmark = pytest.mark.anyio


@dataclass
class Does:
    """A model that makes these calls, the ones in a list all at once, and then stops."""

    turns: list[list[Block]]
    made: int = 0

    def reply(self, request: Request) -> list[Block]:
        self.made += 1
        return self.turns[self.made - 1] if self.made <= len(self.turns) else [say("done")]


@dataclass
class Run:
    requests: list[Request]

    @property
    def calls(self) -> list[ToolCall]:
        return tool_calls(self.requests[-1])

    def schema(self, name: str) -> dict[str, Any]:
        found: dict[str, Any] = our_tools(self.requests[0])[name]["input_schema"]
        return found


async def run(own: list[SdkMcpTool[Any]], *turns: list[Block], **changes: Any) -> Run:
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5",
        tools=[],
        mcp_servers={"rooms": create_sdk_mcp_server("rooms", tools=own)},
        allowed_tools=["mcp__rooms"],
        permission_mode="dontAsk",
        setting_sources=[],
    )
    with Lab(Does(list(turns))) as lab:
        async with ClaudeSDKClient(lab.seal(replace(options, **changes))) as client:
            await client.query("go")
            _ = [message async for message in client.receive_response()]
        return Run(list(lab.api.requests))


def asks(name: str, /, **given: Any) -> Block:
    return call(SERVER + name, **given)


def text(words: str, **more: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": words}], **more}


def echo(name: str, schema: Any, heard: list[dict[str, Any]] | None = None) -> SdkMcpTool[Any]:
    @tool(name, "Say it back.", schema)
    async def handler(given: dict[str, Any]) -> dict[str, Any]:
        if heard is not None:
            heard.append(given)
        return text("fine")

    return handler


# --- What the model is told about an input --------------------------------------------------


async def test_a_type_with_a_note_gives_the_model_a_description() -> None:
    day = Annotated[str, "YYYY-MM-DD"]
    ran = await run([echo("a", {"day": day, "people": int})])
    assert ran.schema("a")["properties"] == {
        "day": {"type": "string", "description": "YYYY-MM-DD"},
        "people": {"type": "integer"},
    }


async def test_a_list_of_choices_and_a_date_silently_become_text() -> None:
    heard: list[dict[str, Any]] = []
    tools = [echo("a", {"size": Literal["small", "large"], "day": date}, heard)]
    ran = await run(tools, [asks("a", size="huge", day="soon")])
    properties = ran.schema("a")["properties"]
    assert properties == {"size": {"type": "string"}, "day": {"type": "string"}}
    assert heard == [{"size": "huge", "day": "soon"}]


class Order(BaseModel):
    size: Literal["small", "large"]
    day: date = Field(description="YYYY-MM-DD")
    people: int = Field(default=1, ge=1)


async def test_a_pydantic_schema_arrives_with_choices_limits_and_descriptions() -> None:
    ran = await run([echo("a", Order.model_json_schema())])
    schema = ran.schema("a")
    assert schema["properties"]["size"]["enum"] == ["small", "large"]
    assert schema["properties"]["day"]["description"] == "YYYY-MM-DD"
    assert schema["properties"]["people"]["minimum"] == 1
    assert schema["required"] == ["size", "day"]


class Explained(BaseModel):
    """A note for colleagues."""

    day: str


async def test_the_docstring_of_the_inputs_goes_to_the_model() -> None:
    ran = await run([echo("a", Explained.model_json_schema())])
    assert ran.schema("a")["description"] == "A note for colleagues."


# --- What is checked before your function runs ----------------------------------------------


@pytest.mark.parametrize(
    ("given", "error"),
    [
        ({"size": "huge", "day": "2027-03-03"}, "'huge' is not one of ['small', 'large']"),
        ({"size": "small", "day": "2027-03-03", "people": 0}, "0 is less than the minimum of 1"),
        ({"size": "small"}, "'day' is a required property"),
    ],
)
async def test_the_schema_is_checked_and_the_model_reads_why(
    given: dict[str, Any], error: str
) -> None:
    heard: list[dict[str, Any]] = []
    ran = await run([echo("a", Order.model_json_schema(), heard)], [asks("a", **given)])
    assert ran.calls[0].failed and ran.calls[0].result == f"Input validation error: {error}"
    assert heard == []


async def test_a_date_is_not_checked_and_neither_are_extra_inputs() -> None:
    """``format`` is only a hint. ``Order.model_validate()`` is what checks it."""
    heard: list[dict[str, Any]] = []
    given = {"size": "small", "day": "03/04/2027", "member": "M-01"}
    ran = await run([echo("a", Order.model_json_schema(), heard)], [asks("a", **given)])
    assert not ran.calls[0].failed and heard == [given]


# --- What the model reads when something goes wrong -----------------------------------------


async def test_an_exception_arrives_as_its_bare_text() -> None:
    @tool("a", "Look it up.", {"room": str})
    async def a(given: dict[str, Any]) -> dict[str, Any]:
        return text({"R-01": "4 seats"}[given["room"]])

    @tool("b", "Fail.", {})
    async def b(_: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError

    ran = await run([a, b], [asks("a", room="R-99")], [asks("b")])
    assert [c.failed for c in ran.calls] == [True, True]
    assert ran.calls[0].result == "'R-99'"
    assert ran.calls[1].result == "Command failed with no output"


@pytest.mark.parametrize(("key", "is_seen"), [("is_error", True), ("isError", False)])
async def test_only_is_error_marks_an_error(key: str, is_seen: bool) -> None:
    @tool("a", "Fail.", {})
    async def a(_: dict[str, Any]) -> dict[str, Any]:
        return text("It didn't work.", **{key: True})

    ran = await run([a], [asks("a")])
    assert ran.calls[0].failed is is_seen


async def test_a_time_with_a_time_zone_gets_through_and_cannot_be_compared() -> None:
    class Start(BaseModel):
        start: clock_time

    ran = await run([echo("a", Start.model_json_schema())], [asks("a", start="09:00:00Z")])
    (answer,) = ran.calls
    assert not answer.failed and answer.result == "fine"
    with pytest.raises(TypeError, match="offset-naive and offset-aware"):
        _ = Start.model_validate({"start": "09:00:00Z"}).start < clock_time(10)


# --- Long answers ---------------------------------------------------------------------------


def speaks(characters: int, **more: Any) -> SdkMcpTool[Any]:
    @tool("a", "Talk.", {}, **more)
    async def a(_: dict[str, Any]) -> dict[str, Any]:
        return text("x" * (characters - 7) + "THE-END")

    return a


@pytest.mark.parametrize(
    ("characters", "is_whole"), [(50_000, True), (50_001, False), (150_000, False)]
)
async def test_an_answer_over_50000_characters_is_cut_and_is_no_error(
    characters: int, is_whole: bool
) -> None:
    ran = await run([speaks(characters)], [asks("a")])
    (answer,) = ran.calls
    assert ("THE-END" in answer.result) is is_whole
    assert answer.was_cut is not is_whole and not answer.failed
    assert is_whole or len(answer.result) < 3_000


async def test_a_tool_can_be_allowed_longer_answers() -> None:
    hint = ToolAnnotations(maxResultSizeChars=200_000)
    ran = await run([speaks(90_000, annotations=hint)], [asks("a")])
    assert "THE-END" in ran.calls[0].result


# --- Several calls at once, and slow ones ---------------------------------------------------


@pytest.mark.parametrize("only_reads", [True, False])
async def test_only_tools_that_say_they_read_run_side_by_side(only_reads: bool) -> None:
    busy, most = 0, 0

    @tool("a", "Wait.", {"n": int}, annotations=ToolAnnotations(readOnlyHint=only_reads))
    async def a(_: dict[str, Any]) -> dict[str, Any]:
        nonlocal busy, most
        busy += 1
        most = max(most, busy)
        await anyio.sleep(0.3)
        busy -= 1
        return text("fine")

    await run([a], [asks("a", n=n) for n in range(3)])
    assert most == (3 if only_reads else 1)


async def test_a_call_that_takes_too_long_is_stopped_and_the_model_is_told() -> None:
    """Your function is cancelled. What it has sent to another system by then isn't undone."""
    ended: list[str] = []

    @tool("a", "Wait.", {})
    async def a(_: dict[str, Any]) -> dict[str, Any]:
        try:
            await anyio.sleep(20)
        except anyio.get_cancelled_exc_class():
            ended.append("cancelled")
            raise
        return text("fine")

    began = time.monotonic()
    ran = await run([a], [asks("a")], env={"MCP_TOOL_TIMEOUT": "1000"})
    assert time.monotonic() - began < 15
    assert ran.calls[0].failed and "timed out after 1s" in ran.calls[0].result
    assert ended == ["cancelled"]


# --- Many tools -----------------------------------------------------------------------------


async def test_without_built_in_tools_the_model_sees_yours_in_full() -> None:
    ran = await run([echo("a", {"day": str})])
    definition = our_tools(ran.requests[0])["a"]
    assert not definition.get("defer_loading")


async def test_with_tool_search_the_model_sees_only_the_names() -> None:
    """That's the default as soon as the built-in tool ToolSearch is there."""
    ran = await run([echo("a", {"day": str})], tools=["ToolSearch"])
    definition = our_tools(ran.requests[0]).get("a")
    assert definition is None or definition["defer_loading"]


async def test_with_the_default_tools_yours_are_held_back_too() -> None:
    definition = our_tools((await run([echo("a", {})], tools=None)).requests[0]).get("a")
    assert definition is None or definition["defer_loading"]


async def test_a_group_of_tools_can_be_taken_away_by_the_start_of_its_name() -> None:
    own = [echo(name, {}) for name in ("parking_book", "parking_cancel", "lunch_book")]
    ran = await run(own, disallowed_tools=["mcp__rooms__parking_*"])
    assert our_tools(ran.requests[0]).keys() == {"lunch_book"}


async def test_a_server_can_be_exempt_from_the_search() -> None:
    server = {**create_sdk_mcp_server("rooms", tools=[echo("a", {"day": str})]), "alwaysLoad": True}
    ran = await run([], tools=["ToolSearch"], mcp_servers={"rooms": server})
    assert not our_tools(ran.requests[0])["a"].get("defer_loading")


async def test_a_search_brings_the_tool_in_full_or_says_that_nothing_fits() -> None:
    look = [[call("ToolSearch", query=words)] for words in ("say", "projector")]
    ran = await run([echo("a", {"day": str})], *look, tools=["ToolSearch"])
    assert "a" in our_tools(ran.requests[1])
    assert "No matching deferred tools found" in str(ran.requests[2]["messages"][-1])


async def test_a_tool_that_was_never_looked_up_can_be_called_with_the_right_inputs() -> None:
    heard: list[dict[str, Any]] = []
    tools = [echo("a", {"day": str}, heard)]
    ran = await run(tools, [asks("a", day="x")], [asks("a")], tools=["ToolSearch"])
    right, wrong = ran.calls
    assert not right.failed and heard == [{"day": "x"}]
    assert wrong.failed and "input schema was not in your prompt" in wrong.result


async def test_a_function_that_blocks_holds_up_the_others() -> None:
    """Even if it promises to read only. All your tools share one event loop."""
    busy, most = 0, 0

    @tool("a", "Wait.", {"n": int}, annotations=ToolAnnotations(readOnlyHint=True))
    async def a(_: dict[str, Any]) -> dict[str, Any]:
        nonlocal busy, most
        busy += 1
        most = max(most, busy)
        time.sleep(0.2)  # noqa: ASYNC251 - like a client that was written before async
        busy -= 1
        return text("fine")

    await run([a], [asks("a", n=n) for n in range(3)])
    assert most == 1


async def test_a_function_that_blocks_cannot_be_stopped_by_the_limit() -> None:
    """The limit is over after a second. The whole program stands still until the function ends."""

    @tool("a", "Wait.", {})
    async def a(_: dict[str, Any]) -> dict[str, Any]:
        time.sleep(3)  # noqa: ASYNC251 - like a client that was written before async
        return text("fine")

    began = time.monotonic()
    ran = await run([a], [asks("a")], env={"MCP_TOOL_TIMEOUT": "1000"})
    assert time.monotonic() - began >= 3
    assert "timed out after 1s" in ran.calls[0].result


async def test_in_a_name_part_of_a_word_is_enough_and_in_a_description_it_is_not() -> None:
    @tool("order_posters", "For the walls.", {})
    async def order_posters(_: dict[str, Any]) -> dict[str, Any]:
        return text("fine")

    @tool("print_job", "Prints banners and flyers.", {})
    async def print_job(_: dict[str, Any]) -> dict[str, Any]:
        return text("fine")

    words = ("poster", "banner", "banners")
    look = [[call("ToolSearch", query=word)] for word in words]
    ran = await run([order_posters, print_job], *look, tools=["ToolSearch"])
    found = [str(request["messages"][-1]) for request in ran.requests[1:]]
    assert "order_posters" in found[0]
    assert "No matching" in found[1]
    assert "print_job" in found[2]


async def test_the_number_of_calls_side_by_side_can_be_limited() -> None:
    busy, most = 0, 0

    @tool("a", "Wait.", {"n": int}, annotations=ToolAnnotations(readOnlyHint=True))
    async def a(_: dict[str, Any]) -> dict[str, Any]:
        nonlocal busy, most
        busy += 1
        most = max(most, busy)
        await anyio.sleep(0.3)
        busy -= 1
        return text("fine")

    env = {"CLAUDE_CODE_MAX_TOOL_USE_CONCURRENCY": "2"}
    await run([a], [asks("a", n=n) for n in range(5)], env=env)
    assert most == 2

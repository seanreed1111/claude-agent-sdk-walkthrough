"""Step 6: live progress, readers who leave, and servers that stop."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import signal
import socket
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
import httpx2
import pytest
from claude_agent_sdk import ClaudeAgentOptions, Message

from dep_doctor.api import Parts
from tests.fakes import TOKENS
from tests.integration.conftest import EXAMPLES, Start
from tests.scripted_api import (
    Block,
    Body,
    Model,
    ScriptedApi,
    call,
    say,
    tool_results,
    user_texts,
    write_slowly,
)

pytestmark = pytest.mark.anyio


def slow_first(slow: Block) -> Model:
    """The first message gets ``slow``. Later ones get everything the model knows."""

    def model(body: Body) -> list[Block]:
        texts = user_texts(body)
        return [slow] if len(texts) == 1 else [say(" | ".join(texts))]

    return model


async def test_a_stream_shows_steps_then_text_then_the_answer(start: Start) -> None:
    def model(body: Body) -> list[Block]:
        if not tool_results(body):
            return [call("Read", file_path="pyproject.toml")]
        return [write_slowly(3, 0.05)]

    async with start(model) as service:
        shop = await service.alice.start("shop")
        async with service.alice.watch(shop, "go") as stream:
            events = [event async for event in stream]
    assert [event["kind"] for event in events] == ["step", "text", "text", "text", "answered"]
    assert events[0]["tool"] == "Read"
    assert events[-1]["text"] == "word word word "
    assert str(service.root) not in json.dumps(events)  # no server paths


@pytest.mark.parametrize("busy_with", ["text", "tool"])
async def test_a_reader_who_leaves_stops_the_agent(start: Start, busy_with: str) -> None:
    cancelled: list[bool] = []
    started = anyio.Event()

    class SlowIndex:
        async def latest_version(self, name: str) -> str:
            started.set()
            try:
                await anyio.sleep(20)
            except asyncio.CancelledError:
                cancelled.append(True)
                raise
            return "1"

    slow = (
        write_slowly(200)
        if busy_with == "text"
        else call("mcp__deps__pypi_latest_version", name="requests")
    )
    change = lambda parts: dataclasses.replace(parts, index=SlowIndex())  # noqa: E731
    async with start(slow_first(slow), change) as service:
        shop = await service.alice.start("shop")
        with anyio.fail_after(8):  # the reply alone would take 20 seconds
            async with service.alice.watch(shop, "slow") as events:
                async for _ in events:
                    break
                if busy_with == "tool":
                    await started.wait()
            [turn] = await service.settled()
        assert turn["outcome"] == "stopped"
        assert 0 < turn["cost_usd"] < turn["reserved_usd"]
        assert cancelled == ([True] if busy_with == "tool" else [])
        # The conversation is free again, and remembers the question.
        assert await service.alice.answer(shop, "again") == "slow | again"


async def test_a_reader_who_never_reads_holds_nothing_up(start: Start) -> None:
    """Its connection fills up. The agent finishes and the conversation is freed anyway."""
    chatty = {"type": "slow_text", "words": ["x" * 2000] * 300, "pause": 0}
    async with start(slow_first(chatty)) as service:
        shop = await service.alice.start("shop")
        url = service.alice.http.base_url
        body = b'{"text": "slow"}'
        head = (
            f"POST /conversations/{shop}/messages/stream HTTP/1.1\r\nHost: x\r\n"
            f"Authorization: Bearer {TOKENS['alice']}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n\r\n"
        )
        connection = socket.socket()
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        connection.connect((url.host, url.port))
        _, writer = await asyncio.open_connection(sock=connection, limit=1024)
        writer.write(head.encode() + body)
        [turn] = await service.settled()
        assert turn["outcome"] == "answered"
        assert await service.alice.answer(shop, "again") == "slow | again"
        writer.transport.abort()


async def test_a_plain_request_goes_on_when_its_client_leaves(start: Start) -> None:
    async with start(slow_first(write_slowly(8))) as service:
        shop = await service.alice.start("shop")
        with anyio.move_on_after(0.5):
            await service.alice.ask(shop, "slow")
        [turn] = await service.settled()
        assert turn["outcome"] == "answered"


async def test_a_run_has_a_time_limit(start: Start) -> None:
    async with start(slow_first(write_slowly(100)), turn_timeout_seconds=3) as service:
        shop = await service.alice.start("shop")
        reply = await service.alice.ask(shop, "slow")
        assert (reply.status_code, reply.json()["reason"]) == (502, "timed_out")
        assert reply.json()["cost_usd"] > 0
        assert await service.alice.answer(shop, "again") == "slow | again"


class StuckAgent:
    """Never gets as far as being connected, or crashes when asked."""

    def __init__(self, options: ClaudeAgentOptions) -> None:
        pass

    @asynccontextmanager
    async def stuck(self) -> AsyncIterator[StuckAgent]:
        await anyio.sleep(60)
        yield self

    @asynccontextmanager
    async def crashing(self) -> AsyncIterator[StuckAgent]:
        yield self

    async def query(self, prompt: str) -> None:
        raise RuntimeError("SECRET-DETAIL")

    async def receive_response(self) -> AsyncIterator[Message]:
        raise RuntimeError("SECRET-DETAIL")
        yield

    async def interrupt(self) -> None:
        raise RuntimeError("SECRET-DETAIL")


async def test_connecting_counts_against_the_time_limit(start: Start) -> None:
    def change(parts: Parts) -> Parts:
        return dataclasses.replace(parts, connect=lambda options: StuckAgent(options).stuck())

    async with start(change=change, turn_timeout_seconds=0.5) as service:
        reply = await service.alice.ask(await service.alice.start("shop"), "hi")
        assert reply.json() == {"kind": "ended", "reason": "timed_out", "cost_usd": 0.0}


async def test_a_bug_in_a_run_ends_that_run_only(start: Start) -> None:
    def change(parts: Parts) -> Parts:
        return dataclasses.replace(parts, connect=lambda options: StuckAgent(options).crashing())

    async with start(change=change) as service:
        shop = await service.alice.start("shop")
        reply = await service.alice.ask(shop, "hi")
        assert reply.status_code == 502
        assert reply.json() == {"kind": "ended", "reason": "crashed", "cost_usd": None}
        async with service.alice.watch(shop, "hi") as events:
            assert [event["reason"] async for event in events] == ["crashed"]
        assert [turn["cost_usd"] for turn in service.turns()] == [None, None]


async def test_sigterm_settles_open_turns(start: Start, tmp_path: Path) -> None:
    """A server in a process of its own, because uvicorn behaves differently inside a test."""
    async with start() as service:  # makes the files and a conversation
        shop = await service.alice.start("shop")
    program = Path(__file__).with_name("server_process.py")
    with ScriptedApi(slow_first(write_slowly(200))) as api:
        process = await anyio.open_process(
            [sys.executable, "-m", "tests.integration.server_process", str(tmp_path), api.url],
            cwd=program.parents[2],
            stderr=subprocess.DEVNULL,
        )
        assert process.stdout is not None
        port = int(await process.stdout.receive())
        headers = {"Authorization": f"Bearer {TOKENS['alice']}"}
        async with httpx2.AsyncClient(headers=headers, timeout=30) as client:
            url = f"http://127.0.0.1:{port}/conversations/{shop}/messages/stream"
            async with client.stream("POST", url, json={"text": "slow"}) as reply:
                lines = reply.aiter_lines()  # kept, or the client would hang up here
                await anext(lines)
                process.send_signal(signal.SIGTERM)
                with anyio.fail_after(10):
                    await process.wait()
    [turn] = service.turns()
    assert turn["outcome"] == "stopped"
    assert turn["cost_usd"] > 0


def test_the_examples_are_there() -> None:
    assert (EXAMPLES / "alice" / "shop" / "pyproject.toml").is_file()

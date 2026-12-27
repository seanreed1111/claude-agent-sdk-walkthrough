"""Runs the whole service: real HTTP, real CLI, scripted model."""

from __future__ import annotations

import dataclasses
import json
import shutil
import socket
import sqlite3
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import httpx2
import pytest
import uvicorn
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient
from fastapi import FastAPI

from dep_doctor.api import Parts, create_app, default_parts
from tests.fakes import FAKE_KEY, TOKENS, FakeAdvisories, FakeIndex, make_settings
from tests.scripted_api import Model, ScriptedApi, repeat_what_you_know

EXAMPLES = Path(__file__).parents[2] / "examples" / "workspaces"


@asynccontextmanager
async def serve(app: FastAPI) -> AsyncIterator[str]:
    """The app behind a real uvicorn on a free port."""
    config = uvicorn.Config(app, port=0, log_level="error", timeout_graceful_shutdown=2)
    server = uvicorn.Server(config)
    async with anyio.create_task_group() as group:
        group.start_soon(server.serve)
        while not server.started:  # noqa: ASYNC110 (uvicorn has no event for it)
            await anyio.sleep(0.01)
        listener = server.servers[0].sockets[0]
        # Small buffers, so a client that doesn't read is felt after a few kilobytes.
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        port = listener.getsockname()[1]
        try:
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True


class User:
    """A client with somebody's token."""

    def __init__(self, url: str, name: str) -> None:
        headers = {"Authorization": f"Bearer {TOKENS[name]}"}
        self.http = httpx2.AsyncClient(base_url=url, headers=headers, timeout=30)

    async def start(self, project: str) -> str:
        reply = await self.http.post("/conversations", json={"project": project})
        assert reply.status_code == 201, reply.text
        return str(reply.json()["id"])

    async def ask(self, conversation: str, text: str) -> httpx2.Response:
        return await self.http.post(f"/conversations/{conversation}/messages", json={"text": text})

    async def answer(self, conversation: str, text: str) -> str:
        reply = await self.ask(conversation, text)
        assert reply.status_code == 200, reply.text
        return str(reply.json()["text"])

    @asynccontextmanager
    async def watch(self, conversation: str, text: str) -> AsyncIterator[AsyncIterator[Any]]:
        path = f"/conversations/{conversation}/messages/stream"
        async with self.http.stream("POST", path, json={"text": text}) as reply:
            assert reply.status_code == 200

            async def events() -> AsyncIterator[Any]:
                async for line in reply.aiter_lines():
                    if line.startswith("data: "):
                        yield json.loads(line.removeprefix("data: "))

            yield events()


@dataclasses.dataclass
class Service:
    api: ScriptedApi
    alice: User
    bob: User
    parts: Parts
    root: Path
    options: list[ClaudeAgentOptions]
    """What each run was started with."""

    def turns(self) -> list[dict[str, Any]]:
        with sqlite3.connect(self.root / "service.db") as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute("SELECT * FROM turns ORDER BY id")]

    async def settled(self, count: int = 1) -> list[dict[str, Any]]:
        """Waits until ``count`` turns are over."""
        with anyio.fail_after(15):
            while sum(t["outcome"] is not None for t in self.turns()) < count:  # noqa: ASYNC110
                await anyio.sleep(0.02)
        return self.turns()


type Start = Callable[..., AbstractAsyncContextManager[Service]]


@pytest.fixture
def start(tmp_path: Path) -> Start:
    """Start the service, as often as you like, always on the same files."""
    root = tmp_path.resolve()
    shutil.copytree(EXAMPLES, root / "workspaces")

    @asynccontextmanager
    async def start(
        model: Model = repeat_what_you_know,
        change: Callable[[Parts], Parts] = lambda parts: parts,
        **settings: Any,
    ) -> AsyncIterator[Service]:
        config = make_settings(
            workspaces_dir=root / "workspaces",
            database_path=root / "service.db",
            demo_tokens=TOKENS,
            **{"daily_budget_usd": 100, **settings},
        )
        options: list[ClaudeAgentOptions] = []
        with ScriptedApi(model) as api:

            def connect(given: ClaudeAgentOptions) -> ClaudeSDKClient:
                options.append(given)
                return ClaudeSDKClient(dataclasses.replace(given, env={**given.env, **api.env()}))

            parts = change(
                dataclasses.replace(
                    default_parts(config),
                    index=FakeIndex(),
                    advisories=FakeAdvisories(),
                    connect=connect,
                )
            )
            async with serve(create_app(config, FAKE_KEY, parts)) as url:
                alice, bob = User(url, "alice"), User(url, "bob")
                async with alice.http, bob.http:
                    yield Service(api, alice, bob, parts, root, options)

    return start

"""Steps 1 and 2: what is wrong with the simplest version."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
import pytest
from claude_agent_sdk import ClaudeAgentOptions

from dep_doctor.starting_point import create_starting_point
from tests.fakes import FAKE_KEY
from tests.integration.conftest import serve
from tests.scripted_api import ScriptedApi

pytestmark = pytest.mark.anyio


@asynccontextmanager
async def starting_point(tmp_path: Path) -> AsyncIterator[Callable[[str, str], Awaitable[str]]]:
    """The simplest version in a folder without any conversation. Yields ``say(path, text)``."""
    with ScriptedApi() as api:
        env = {
            "ANTHROPIC_API_KEY": FAKE_KEY.get_secret_value(),
            "CLAUDE_CONFIG_DIR": str(tmp_path / "config"),
            **api.env(),
        }
        options = ClaudeAgentOptions(cwd=tmp_path, setting_sources=[], tools=[], env=env)
        async with (
            serve(create_starting_point(options)) as url,
            httpx2.AsyncClient(base_url=url, timeout=30) as http,
        ):

            async def say(path: str, text: str) -> str:
                return str((await http.post(path, json={"text": text})).json()["text"])

            yield say


async def test_ask_forgets(tmp_path: Path) -> None:
    async with starting_point(tmp_path) as say:
        await say("/ask", "I am Alice")
        assert await say("/ask", "Who am I?") == "Who am I?"


async def test_chat_mixes_people_up(tmp_path: Path) -> None:
    """There is only one conversation here, so "the latest one" doesn't depend on file times."""
    async with starting_point(tmp_path) as say:
        await say("/ask", "I am Alice")
        await say("/chat", "I am Bob")
        assert await say("/chat", "Who am I?") == "I am Alice | I am Bob | Who am I?"


def test_it_never_touches_your_own_sessions() -> None:
    with pytest.raises(ValueError, match="CLAUDE_CONFIG_DIR"):
        create_starting_point(ClaudeAgentOptions())

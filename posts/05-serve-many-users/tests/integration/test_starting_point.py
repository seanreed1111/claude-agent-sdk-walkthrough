"""Steps 1 and 2: what is wrong with the simplest version."""

from __future__ import annotations

from pathlib import Path

import httpx2
import pytest
from claude_agent_sdk import ClaudeAgentOptions

from dep_doctor.starting_point import create_starting_point
from tests.fakes import FAKE_KEY
from tests.integration.conftest import serve
from tests.scripted_api import ScriptedApi

pytestmark = pytest.mark.anyio


async def test_the_starting_point_forgets_or_mixes_people_up(tmp_path: Path) -> None:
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

            await say("/ask", "I am Alice")
            assert await say("/ask", "Who am I?") == "Who am I?"
            await say("/chat", "I am Alice")
            await say("/chat", "I am Bob")
            assert "I am Alice | I am Bob" in await say("/chat", "Who am I?")


def test_it_never_touches_your_own_sessions() -> None:
    with pytest.raises(ValueError, match="CLAUDE_CONFIG_DIR"):
        create_starting_point(ClaudeAgentOptions())

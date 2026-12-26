"""Choice 2. ``tools`` is a fence, ``allowed_tools`` is a fast lane, and both need lists."""

from __future__ import annotations

import pytest
from claude_agent_sdk import create_sdk_mcp_server, tool

from tests.helpers import just_talk, run, run_all

pytestmark = pytest.mark.anyio


async def test_what_each_spelling_leaves_the_agent_with() -> None:
    ran = await run_all(
        {
            "nothing set": lambda: run(just_talk),
            "allowed_tools=['Read']": lambda: run(just_talk, allowed_tools=["Read"]),
            "tools=['Read']": lambda: run(just_talk, tools=["Read"]),
            "tools='Read'": lambda: run(just_talk, tools="Read"),
            "tools=('Read',)": lambda: run(just_talk, tools=("Read",)),
            "tools=['Raed']": lambda: run(just_talk, tools=["Raed"]),
            "disallowed_tools=['Bash']": lambda: run(just_talk, disallowed_tools=["Bash"]),
            "disallowed_tools='Bash'": lambda: run(just_talk, disallowed_tools="Bash"),
        }
    )
    assert {name: (len(r.tools), "Bash" in r.tools) for name, r in ran.items()} == {
        "nothing set": (22, True),
        "allowed_tools=['Read']": (22, True),
        "tools=['Read']": (1, False),
        "tools='Read'": (22, True),
        "tools=('Read',)": (22, True),
        "tools=['Raed']": (0, False),
        "disallowed_tools=['Bash']": (22, False),
        "disallowed_tools='Bash'": (22, True),
    }
    assert all(r.raised is None for r in ran.values())


async def test_allowed_tools_can_even_add_tools() -> None:
    ran = await run(just_talk, allowed_tools=["Read", "Glob"])  # as in flawed.py
    assert len(ran.tools) == 24
    assert {"Bash", "Glob", "Grep"} <= set(ran.tools)


async def test_tools_covers_built_in_tools_only() -> None:
    @tool("ping", "Say pong", {})
    async def ping(args):
        return {"content": [{"type": "text", "text": "pong"}]}

    server = create_sdk_mcp_server("mine", tools=[ping])
    ran = await run(just_talk, tools=["Read"], mcp_servers={"mine": server})
    assert sorted(ran.tools) == ["Read", "mcp__mine__ping"]

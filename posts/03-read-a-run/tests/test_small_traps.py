"""The smaller traps in the post's table."""

from __future__ import annotations

import pytest
from claude_agent_sdk import ProcessError, create_sdk_mcp_server, tool

from read_a_run.scripted_api import call
from tests.helpers import Play, just_talk, run, run_all

pytestmark = pytest.mark.anyio


def tool_returning(value):
    @tool("lookup", "Look something up", {})
    async def lookup(args):
        return value

    return lambda: run(
        lambda repo: Play([call("mcp__mine__lookup")]),
        mcp_servers={"mine": create_sdk_mcp_server("mine", tools=[lookup])},
        allowed_tools=["mcp__mine__lookup"],
    )


async def test_what_claude_is_told_about_a_tool_result() -> None:
    text = [{"type": "text", "text": "PyPI is down"}]
    ran = await run_all(
        {
            "is_error": tool_returning({"content": text, "is_error": True}),
            "isError": tool_returning({"content": text, "isError": True}),
            "result": tool_returning({"result": 1}),
        }
    )

    def told(name: str):
        return ran[name].requests[-1]["messages"][-1]["content"][0]

    assert told("is_error").get("is_error") is True
    assert not told("isError").get("is_error")
    assert "completed with no output" in str(told("result")["content"])


async def test_the_real_error_text_only_reaches_the_stderr_callback() -> None:
    lines: list[str] = []
    with pytest.raises(ProcessError) as caught:
        await run(just_talk, max_budget_usd=0, stderr=lines.append)
    assert "max-budget-usd" not in str(caught.value.stderr)
    assert "max-budget-usd" in "".join(lines)

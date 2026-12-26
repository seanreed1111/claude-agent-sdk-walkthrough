from __future__ import annotations

import io

from claude_agent_sdk import (
    AssistantMessage,
    SystemMessage,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from dep_doctor.render import render_message
from tests.fakes import init_message, result_message, text_message


def rendered(message) -> str:
    out = io.StringIO()
    render_message(message, out)
    return out.getvalue()


def test_init_line() -> None:
    assert rendered(init_message()) == "[init] model=claude-sonnet-5-5 tools=0 session=s-1\n"


def test_assistant_text() -> None:
    assert rendered(text_message("requests 2.25.0 is outdated")) == "requests 2.25.0 is outdated\n"


def test_tool_call_and_result() -> None:
    call = AssistantMessage(
        content=[ToolUseBlock(id="t1", name="Read", input={"file_path": "pyproject.toml"})],
        model="claude-sonnet-5-5",
    )
    result = UserMessage(
        content=[ToolResultBlock(tool_use_id="t1", content="denied", is_error=True)]
    )
    assert rendered(call) == '[tool call] Read {"file_path": "pyproject.toml"}\n'
    assert rendered(result) == "[tool result] error denied\n"


def test_result_line() -> None:
    assert rendered(result_message()) == "[result] success turns=1 cost=$0.0123 session=s-1\n"


def test_other_system_messages_are_quiet() -> None:
    assert rendered(SystemMessage(subtype="status", data={})) == ""


def test_init_lists_mcp_servers_and_warns_on_failure() -> None:
    message = SystemMessage(
        subtype="init",
        data={
            "model": "m",
            "tools": [],
            "session_id": "s",
            "mcp_servers": [
                {"name": "deps", "status": "connected"},
                {"name": "osv", "status": "failed"},
            ],
        },
    )
    lines = rendered(message).splitlines()
    assert lines[1:] == [
        "[mcp] deps: connected",
        "[mcp] osv: failed",
        "[warning] MCP server osv is failed",
    ]


def test_structured_output_call_is_labelled_not_dumped() -> None:
    call = AssistantMessage(
        content=[ToolUseBlock(id="t9", name="StructuredOutput", input={"project": "x"})],
        model="claude-sonnet-5-5",
    )
    assert rendered(call) == "[tool call] StructuredOutput (final report)\n"

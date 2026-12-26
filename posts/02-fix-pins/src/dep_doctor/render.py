"""Prints the agent loop as it happens, one line per event."""

from __future__ import annotations

import json
from typing import Any, TextIO

from claude_agent_sdk import (
    AssistantMessage,
    Message,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)


def _short(value: Any, limit: int = 120) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= limit else text[: limit - 3] + "..."


# Calls the agent makes on its own behalf, not steps of the audit.
_LABELS = {
    "ToolSearch": "ToolSearch (finding deferred MCP tools)",
    "StructuredOutput": "StructuredOutput (final report)",
}


def _label(block: ToolUseBlock) -> str:
    return _LABELS.get(block.name, block.name)


def _detail(block: ToolUseBlock) -> str:
    if block.name == "StructuredOutput":
        return ""
    if block.name == "Edit":
        return (
            f" {_short(block.input.get('old_string'))} -> {_short(block.input.get('new_string'))}"
        )
    return f" {_short(block.input)}"


def render_message(message: Message, out: TextIO) -> None:
    """Write a human-readable line (or block) for one message from the agent loop."""
    match message:
        case SystemMessage(subtype="init", data=data):
            tools = data.get("tools", [])
            print(
                f"[init] model={data.get('model')} tools={len(tools)} "
                f"session={data.get('session_id')}",
                file=out,
            )
            for server in data.get("mcp_servers", []):
                status = server.get("status")
                print(f"[mcp] {server.get('name')}: {status}", file=out)
                if status in ("failed", "needs-auth"):
                    print(f"[warning] MCP server {server.get('name')} is {status}", file=out)
        case SystemMessage():
            pass  # other system events (status, hooks) are noise for this walkthrough
        case AssistantMessage(content=blocks):
            for block in blocks:
                if isinstance(block, TextBlock):
                    print(block.text, file=out)
                elif isinstance(block, ToolUseBlock):
                    print(f"[tool call] {_label(block)}{_detail(block)}", file=out)
        case UserMessage(content=list() as blocks):
            for block in blocks:
                if isinstance(block, ToolResultBlock):
                    status = "error" if block.is_error else "ok"
                    print(f"[tool result] {status} {_short(block.content)}", file=out)
                elif isinstance(block, TextBlock):  # what a Stop hook told the agent
                    print(f"[sent back] {_short(block.text, 200)}", file=out)
        case ResultMessage() as result:
            cost = f"${result.total_cost_usd:.4f}" if result.total_cost_usd is not None else "n/a"
            print(
                f"[result] {result.subtype} turns={result.num_turns} cost={cost} "
                f"session={result.session_id}",
                file=out,
            )
        case _:
            pass  # stream events, rate-limit events and friends are not shown

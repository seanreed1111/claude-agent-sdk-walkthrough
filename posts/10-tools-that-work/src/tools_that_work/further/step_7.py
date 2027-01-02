"""Step 7: fifty tools. The model gets the few that it always needs, and looks up the others."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

from claude_agent_sdk import ClaudeAgentOptions, McpSdkServerConfig


def with_many_tools(
    options: ClaudeAgentOptions, rooms: McpSdkServerConfig, building: McpSdkServerConfig
) -> ClaudeAgentOptions:
    """The agent of the lesson, with everything else in the building behind a search."""
    # The CLI knows "alwaysLoad". The SDK's type for a server in your process doesn't (0.2.205).
    always_there = cast(McpSdkServerConfig, {**rooms, "alwaysLoad": True})
    return replace(
        options,
        tools=["ToolSearch"],  # the only built-in tool. Without it, every definition is sent
        mcp_servers={"rooms": always_there, "building": building},
        allowed_tools=["mcp__rooms", "mcp__building"],
    )

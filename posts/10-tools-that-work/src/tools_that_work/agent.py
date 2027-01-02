"""The agent. No step changes it: everything that goes wrong here comes from its tools."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    McpSdkServerConfig,
    ResultMessage,
)

from tools_that_work.config import Settings
from tools_that_work.rooms import RoomSystem

Seal = Callable[[ClaudeAgentOptions], ClaudeAgentOptions]
# What you write: it gets the booking system and the member who is signed in.
MakeServer = Callable[[RoomSystem, str], McpSdkServerConfig]


@dataclass(frozen=True)
class Report:
    answer: str
    outcome: str  # the ResultMessage's subtype


def agent_options(
    server: McpSdkServerConfig, member: str, settings: Settings
) -> ClaudeAgentOptions:
    env = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
    if settings.anthropic_api_key is not None:
        env["ANTHROPIC_API_KEY"] = settings.anthropic_api_key.get_secret_value()
    return ClaudeAgentOptions(
        model=settings.model,
        system_prompt=f"You book rooms in a shared office. The member signed in is {member}.",
        tools=[],  # only yours: no shell, no files, no web
        mcp_servers={"rooms": server},
        strict_mcp_config=True,
        allowed_tools=["mcp__rooms"],  # all tools of this server, whatever you call them
        permission_mode="dontAsk",
        setting_sources=[],
        verbatim_prompts=True,
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        env=env,
    )


async def run_agent(options: ClaudeAgentOptions, request: str) -> Report:
    report = Report(answer="", outcome="no result")
    async with ClaudeSDKClient(options) as client:
        await client.query(request)
        async for message in client.receive_response():
            if isinstance(message, ResultMessage):
                report = Report(answer=message.result or "", outcome=message.subtype)
    return report

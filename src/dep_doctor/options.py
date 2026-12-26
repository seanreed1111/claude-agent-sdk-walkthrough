"""Builds the ``ClaudeAgentOptions`` for the audit agent.

This file grows in every part of the walkthrough. Part 1: no tools at all.
"""

from __future__ import annotations

from typing import Any

from claude_agent_sdk import ClaudeAgentOptions

from dep_doctor.config import Settings
from dep_doctor.keys import ApiKeyProvider
from dep_doctor.prompts import SYSTEM_PROMPT


def build_options(settings: Settings, key_provider: ApiKeyProvider) -> ClaudeAgentOptions:
    """Options for one audit run, built from settings and an API key provider."""
    key = key_provider.api_key()
    # The key reaches the bundled CLI subprocess through the SDK, never through
    # os.environ. With no key, the CLI falls back to its own `claude login`.
    env = {"ANTHROPIC_API_KEY": key.get_secret_value()} if key is not None else {}
    # Auto memory is the notes Claude Code keeps about a folder. setting_sources=[] below
    # doesn't cover it, so it needs its own switch.
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    return ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        model=settings.model,
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        # tools=[] removes every built-in tool. allowed_tools=[] would not: it only
        # pre-approves tools, it doesn't take any away.
        tools=[],
        # Send every prompt exactly as written. By default the CLI expands "@path" in a
        # prompt, so a pyproject.toml containing "@.env" would put your .env in the request.
        verbatim_prompts=True,
        # Ignore the reader's own ~/.claude settings, hooks, CLAUDE.md and MCP servers,
        # so everyone who runs this gets the same agent.
        setting_sources=[],
        strict_mcp_config=True,
        env=env,
    )


def describe_options(options: ClaudeAgentOptions) -> dict[str, Any]:
    """A printable summary of the options. Never includes the API key itself."""
    return {
        "model": options.model,
        "max_turns": options.max_turns,
        "max_budget_usd": options.max_budget_usd,
        "tools": options.tools,
        "allowed_tools": options.allowed_tools,
        "verbatim_prompts": options.verbatim_prompts,
        "setting_sources": options.setting_sources,
        "strict_mcp_config": options.strict_mcp_config,
        "auto_memory": options.env.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") != "1",
        "api_key": "set" if options.env.get("ANTHROPIC_API_KEY") else "not set (uses claude login)",
    }

"""Builds the ``ClaudeAgentOptions`` for the audit agent.

This file grows in every part of the walkthrough.
Part 2: the agent reads the project itself with Read and Glob, behind a permission gate.
Part 3: a custom pypi_latest_version tool, served as an in-process MCP server.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions

from dep_doctor.config import Settings
from dep_doctor.keys import ApiKeyProvider
from dep_doctor.permissions import ALLOWED_TOOLS, make_can_use_tool, make_secret_file_hook
from dep_doctor.prompts import SYSTEM_PROMPT
from dep_doctor.pypi import PackageIndex
from dep_doctor.tools import PYPI_TOOL, SERVER_KEY, make_deps_server


def build_options(
    settings: Settings,
    project_dir: Path,
    key_provider: ApiKeyProvider,
    index: PackageIndex,
) -> ClaudeAgentOptions:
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
        # The agent works inside the audited project.
        cwd=project_dir,
        # tools= is the list of built-in tools that exist for this agent at all.
        # Grep is left out: one Grep call could print a .env value without naming it.
        tools=list(ALLOWED_TOOLS),
        # Custom tools live on MCP servers. The dict key ("deps") becomes the middle
        # of each tool's name: mcp__deps__pypi_latest_version.
        mcp_servers={SERVER_KEY: make_deps_server(index)},
        # MCP tools need an allow entry (or the callback) to run. No entry for Read or
        # Glob: a bare "Read" here auto-approves every Read, and can_use_tool would
        # never be asked.
        allowed_tools=[PYPI_TOOL],
        permission_mode="default",
        hooks={"PreToolUse": [make_secret_file_hook(project_dir)]},
        can_use_tool=make_can_use_tool(project_dir),
        # Send every prompt exactly as written. By default the CLI expands "@path" in a
        # prompt, so a question mentioning "@.env" would get past the permission gate.
        verbatim_prompts=True,
        # Ignore the reader's own ~/.claude settings, hooks, CLAUDE.md and MCP servers,
        # so everyone who runs this gets the same agent.
        setting_sources=[],
        strict_mcp_config=True,
        env=env,
    )


def _servers(options: ClaudeAgentOptions) -> dict[str, Any]:
    # mcp_servers may also be a path to an MCP config file; we always pass a dict.
    return dict(options.mcp_servers) if isinstance(options.mcp_servers, dict) else {}


def describe_options(options: ClaudeAgentOptions) -> dict[str, Any]:
    """A printable summary of the options. Never includes the API key itself."""
    return {
        "model": options.model,
        "max_turns": options.max_turns,
        "max_budget_usd": options.max_budget_usd,
        "cwd": str(options.cwd),
        "tools": options.tools,
        "allowed_tools": options.allowed_tools,
        "verbatim_prompts": options.verbatim_prompts,
        "permission_mode": options.permission_mode,
        "hooks": {
            event: [matcher.matcher for matcher in matchers]
            for event, matchers in (options.hooks or {}).items()
        },
        "can_use_tool": options.can_use_tool is not None,
        "mcp_servers": {
            name: config.get("type", "stdio") for name, config in _servers(options).items()
        },
        "setting_sources": options.setting_sources,
        "strict_mcp_config": options.strict_mcp_config,
        "auto_memory": options.env.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") != "1",
        "api_key": "set" if options.env.get("ANTHROPIC_API_KEY") else "not set (uses claude login)",
    }

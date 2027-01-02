"""The options that no step changes. They are the same choices as in the earlier posts."""

from __future__ import annotations

from claude_agent_sdk import ClaudeAgentOptions

from long_runs.config import Settings
from long_runs.drive import SharedDrive
from long_runs.tools import ALL_TOOLS, drive_server


def base_options(drive: SharedDrive, settings: Settings) -> ClaudeAgentOptions:
    env = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
    if settings.anthropic_api_key is not None:
        env["ANTHROPIC_API_KEY"] = settings.anthropic_api_key.get_secret_value()
    return ClaudeAgentOptions(
        model=settings.model,
        tools=[],  # no shell, no files, no web
        mcp_servers={"drive": drive_server(drive)},
        strict_mcp_config=True,
        allowed_tools=list(ALL_TOOLS),
        permission_mode="dontAsk",
        setting_sources=[],  # so no CLAUDE.md either. Step 2 is about that
        verbatim_prompts=True,
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        env=env,
    )

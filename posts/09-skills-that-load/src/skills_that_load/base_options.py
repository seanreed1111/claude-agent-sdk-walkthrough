"""The options that no step changes. They are the same choices as in the earlier posts."""

from __future__ import annotations

from claude_agent_sdk import ClaudeAgentOptions

from skills_that_load.config import Settings
from skills_that_load.desk import HelpDesk
from skills_that_load.tools import ALL_TOOLS, desk_server


def base_options(desk: HelpDesk, settings: Settings) -> ClaudeAgentOptions:
    env = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
    if settings.anthropic_api_key is not None:
        env["ANTHROPIC_API_KEY"] = settings.anthropic_api_key.get_secret_value()
    return ClaudeAgentOptions(
        model=settings.model,
        system_prompt="You answer the tickets of a small furniture shop, one at a time.",
        tools=[],  # no shell, no files, no web
        mcp_servers={"desk": desk_server(desk)},
        strict_mcp_config=True,
        allowed_tools=list(ALL_TOOLS),
        permission_mode="dontAsk",
        setting_sources=[],  # no settings, hooks or CLAUDE.md from the folder it runs in
        verbatim_prompts=True,
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        env=env,
    )

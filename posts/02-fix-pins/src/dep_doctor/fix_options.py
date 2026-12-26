"""Builds the ``ClaudeAgentOptions`` for the fixing agent.

It is a different agent from the auditor, with its own short list of tools. The auditor
reads anything in the project and calls two MCP servers but can't write. The fixer can
write, but only what ``fix_policy`` allows, and it has no way to reach the network.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions

from dep_doctor.config import Settings
from dep_doctor.fix_policy import FIX_TOOLS, fix_policy
from dep_doctor.keys import ApiKeyProvider
from dep_doctor.permissions import make_policy_callback, make_policy_hook
from dep_doctor.plan import UpgradePlan
from dep_doctor.prompts import FIX_SYSTEM_PROMPT


def build_fix_options(
    settings: Settings, project_dir: Path, key_provider: ApiKeyProvider, plan: UpgradePlan
) -> ClaudeAgentOptions:
    """Options for one fix run."""
    key = key_provider.api_key()
    env = {"ANTHROPIC_API_KEY": key.get_secret_value()} if key is not None else {}
    policy = partial(fix_policy, project_dir, plan)
    return ClaudeAgentOptions(
        system_prompt=FIX_SYSTEM_PROMPT,
        model=settings.model,
        max_turns=settings.fix_max_turns,
        max_budget_usd=settings.max_budget_usd,
        cwd=project_dir,
        tools=list(FIX_TOOLS),
        # No "Edit" in allowed_tools and no acceptEdits: either one would approve every
        # edit before can_use_tool is asked. In default mode each edit needs a yes, and
        # the callback gives it only to edits the policy allows.
        permission_mode="default",
        can_use_tool=make_policy_callback(policy),
        # The same policy, first in line for every tool call.
        hooks={"PreToolUse": [make_policy_hook(policy)]},
        setting_sources=[],
        strict_mcp_config=True,
        env=env,
    )

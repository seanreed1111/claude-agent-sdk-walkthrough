"""Builds the ``ClaudeAgentOptions`` for the fixing agent.

It is a different agent from the auditor, with its own short list of tools. The auditor
reads anything in the project and calls two MCP servers but can't write. The fixer can
write, but only what ``fix_policy`` allows, and it has no way to reach the network.

Post 2, step 1: the Edit tool behind a policy.
Post 2, step 2: a PostToolUse hook that checks the pins still resolve.
Post 2, step 3: a Stop hook that sends the agent back while the tests fail.
Post 2, step 4: file checkpoints, so ``fixer.py`` can undo a run that doesn't pass.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions

from dep_doctor.checks import CheckLog, ProjectChecks
from dep_doctor.config import Settings
from dep_doctor.fix_hooks import make_resolve_hook, make_test_hook
from dep_doctor.fix_policy import FIX_TOOLS, fix_policy
from dep_doctor.gate import Gate
from dep_doctor.keys import ApiKeyProvider
from dep_doctor.permissions import make_policy_callback, make_policy_hook
from dep_doctor.plan import UpgradePlan
from dep_doctor.prompts import FIX_SYSTEM_PROMPT
from dep_doctor.tools import CHECKS_SERVER_KEY, make_checks_server


def build_fix_options(
    settings: Settings,
    project_dir: Path,
    key_provider: ApiKeyProvider,
    plan: UpgradePlan,
    checks: ProjectChecks,
    log: CheckLog,
    gate: Gate,
) -> ClaudeAgentOptions:
    """Options for one fix run."""
    key = key_provider.api_key()
    env = {"ANTHROPIC_API_KEY": key.get_secret_value()} if key is not None else {}
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"  # setting_sources=[] doesn't cover it
    policy = partial(fix_policy, project_dir, plan)
    check_timeout = settings.fix_check_timeout_seconds
    return ClaudeAgentOptions(
        system_prompt=FIX_SYSTEM_PROMPT,
        model=settings.model,
        max_turns=settings.fix_max_turns,
        max_budget_usd=settings.max_budget_usd,
        cwd=project_dir,
        tools=list(FIX_TOOLS),
        mcp_servers={CHECKS_SERVER_KEY: make_checks_server(log)},
        # Nothing in allowed_tools and no acceptEdits: either one would approve calls
        # before can_use_tool is asked. In default mode each edit needs a yes, and the
        # callback gives it only to edits the policy allows.
        permission_mode="default",
        can_use_tool=make_policy_callback(policy),
        hooks={
            # The same policy, first in line for every tool call.
            "PreToolUse": [make_policy_hook(policy)],
            "PostToolUse": [make_resolve_hook(project_dir, checks, log, check_timeout)],
            "Stop": [make_test_hook(gate, settings.fix_max_retries, check_timeout)],
        },
        # Back up each file before the agent's first edit to it, and play our prompt back
        # in the message stream with its id: that id names the state to rewind to.
        enable_file_checkpointing=True,
        extra_args={"replay-user-messages": None},
        # Send the prompt as written: no "@path" in it is ever expanded into a file.
        verbatim_prompts=True,
        # No output_format, unlike the audit: once a structured answer matches its
        # schema the run can end even though the Stop hook said no.
        setting_sources=[],
        strict_mcp_config=True,
        env=env,
    )

"""The agent supervisor with real subagents: one run, one ``ClaudeAgentOptions``."""

from __future__ import annotations

import json
from typing import Any

from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions

from dep_doctor.config import Settings
from dep_doctor.contracts import Assignment, Review, Role, json_schema
from dep_doctor.desk import Desk
from dep_doctor.handoffs import DESK_KEY, Handoffs, filing_tool
from dep_doctor.keys import ApiKeyProvider
from dep_doctor.sources import Sources
from dep_doctor.specialists import SOURCE_TOOLS, SOURCES_KEY, SPECIALISTS, Specialist
from dep_doctor.tools import make_sources_server

SUPERVISOR_RULES = """\
Find out, for every package, whether this project can move to the target version. Ask the
security and the changes specialist about each package. If the changes report lists breaking
changes, then ask the usage specialist whether this project's code is affected. Ask for
independent work in one go, so it runs at the same time.

Every answer you get is JSON with a "status":
- done: a checked report.
- failed: the specialist explains what stopped it.
- lost: the specialist never reported. The program filled this in.
For failed and lost, follow "next_step": retry sends the same assignment once more, reword
sends it again with a clearer "focus", and give_up means going on without that report.

Your final answer is the review: one decision per package. "upgrade" needs a changes report
with nothing that affects this project. "change_code_first" means the usage report found
affected lines. Without the reports to tell, decide "hold". Never treat a failure as good news.
"""

_SUBAGENT_PROMPT = f"""\
You lead a team that reviews dependency upgrades. You can't look anything up yourself: you ask
your specialists with the Agent tool. The "prompt" must be one JSON object and nothing else,
matching this schema:
{json.dumps(json_schema(Assignment))}

{SUPERVISOR_RULES}"""


def review_prompt(desk: Desk) -> str:
    upgrades = [upgrade.model_dump() for upgrade in desk.upgrades.values()]
    return f"Review these upgrades:\n{json.dumps(upgrades, indent=1)}"


def base_options(settings: Settings, key_provider: ApiKeyProvider) -> dict[str, Any]:
    """What every run in this package has in common."""
    key = key_provider.api_key()
    return {
        # Ignore the reader's own ~/.claude settings, agents, hooks and CLAUDE.md files.
        "setting_sources": [],
        "strict_mcp_config": True,
        "permission_mode": "default",
        # Text such as "@notes.txt" in a prompt stays text. Otherwise the CLI opens the file.
        "verbatim_prompts": True,
        "env": {
            **({"ANTHROPIC_API_KEY": key.get_secret_value()} if key is not None else {}),
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            # Wait for subagents and long tool calls instead of moving them to the background.
            "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
            # Counts tries, not retries, and only for output_format. Subagents have none.
            "MAX_STRUCTURED_OUTPUT_RETRIES": str(settings.max_tries),
        },
    }


def definition(specialist: Specialist, settings: Settings) -> AgentDefinition:
    how = (
        f"Hand in the outcome with {filing_tool(specialist.role)}, once. "
        "If it says what is wrong, correct that and file again."
    )
    return AgentDefinition(
        description=specialist.description,
        prompt=specialist.prompt(how),
        tools=[*specialist.tools, filing_tool(specialist.role)],
        model=settings.specialist_model,
        maxTurns=settings.specialist_max_turns,
    )


def build_subagent_options(
    settings: Settings, key_provider: ApiKeyProvider, sources: Sources, desk: Desk
) -> ClaudeAgentOptions:
    """Options for the supervisor. Its subagents live inside them."""
    base = base_options(settings, key_provider)
    handoffs = Handoffs(desk, settings.max_tries)
    roles: list[Role] = list(SPECIALISTS)
    base["env"] |= {
        # Without this, the supervisor may also pick a built-in general-purpose agent.
        "CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS": "1",
    }
    return ClaudeAgentOptions(
        system_prompt=_SUBAGENT_PROMPT,
        model=settings.model,
        max_turns=settings.max_turns,
        # One budget for the whole tree: every subagent's requests count towards it.
        max_budget_usd=settings.max_budget_usd,
        cwd=desk.project_dir,
        # The most any agent in this run can have. Read and Glob are here for the usage
        # specialist, so the supervisor would have them too. The hook takes them away.
        tools=["Agent", "Read", "Glob"],
        agents={role: definition(SPECIALISTS[role], settings) for role in roles},
        mcp_servers={SOURCES_KEY: make_sources_server(sources), DESK_KEY: handoffs.server()},
        allowed_tools=[*SOURCE_TOOLS, *(filing_tool(role) for role in roles)],
        hooks=handoffs.hooks(),
        output_format={"type": "json_schema", "schema": json_schema(Review)},
        **base,
    )

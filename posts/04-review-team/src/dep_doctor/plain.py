"""Step 1: the smallest supervisor with a subagent. Text in, text out, nothing checked.

This is what most subagent code looks like. The other modules replace it piece by piece.
"""

from __future__ import annotations

import json

from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions, ResultMessage

from dep_doctor.config import Settings
from dep_doctor.contracts import Upgrade
from dep_doctor.keys import ApiKeyProvider
from dep_doctor.runner import AgentRunner
from dep_doctor.sources import Sources
from dep_doctor.specialists import CHANGELOG_TOOL, SOURCES_KEY, SPECIALISTS
from dep_doctor.subagents import base_options
from dep_doctor.tools import make_sources_server


def build_plain_options(
    settings: Settings, key_provider: ApiKeyProvider, sources: Sources
) -> ClaudeAgentOptions:
    changes = SPECIALISTS["changes"]
    return ClaudeAgentOptions(
        system_prompt="Ask the changes agent what breaks between the two versions. "
        "Then say in two sentences whether the upgrade is safe.",
        model=settings.model,
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        tools=["Agent"],
        agents={
            "changes": AgentDefinition(
                description=changes.description,
                prompt=changes.instructions,
                tools=[CHANGELOG_TOOL],
                model=settings.specialist_model,
                maxTurns=settings.specialist_max_turns,
            )
        },
        mcp_servers={SOURCES_KEY: make_sources_server(sources)},
        allowed_tools=[CHANGELOG_TOOL],
        **base_options(settings, key_provider),
    )


async def ask_in_plain_text(
    runner: AgentRunner, options: ClaudeAgentOptions, upgrade: Upgrade
) -> str:
    answer = ""
    async for message in runner.run(json.dumps(upgrade.model_dump()), options):
        if isinstance(message, ResultMessage):
            answer = message.result or f"no answer: {message.subtype}"
    return answer

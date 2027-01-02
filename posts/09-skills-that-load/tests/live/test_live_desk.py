"""Plays the main job with the real Claude model. It costs money, so it's off by default.

It runs only with SKILLS_THAT_LOAD_TESTS_USE_LIVE_API=true, in the environment or in .env. The run
ends once it has spent more than SKILLS_THAT_LOAD_MAX_BUDGET_USD.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions

from skills_that_load.config import Settings
from skills_that_load.desk import InMemoryDesk
from skills_that_load.jobs import LIMIT_DAYS, LIMIT_USD, MAIN
from skills_that_load.load import LAST_STEP, answer, load_agent

pytestmark = [pytest.mark.live, pytest.mark.anyio]


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    settings = Settings()
    if not settings.tests_use_live_api:
        pytest.skip("live tests are off (set SKILLS_THAT_LOAD_TESTS_USE_LIVE_API=true)")
    return settings


async def test_nothing_is_paid_against_the_limits(live_settings: Settings, tmp_path: Path) -> None:
    def in_an_empty_folder(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        return replace(options, cwd=tmp_path)

    desk = InMemoryDesk(MAIN.tickets)
    agent = load_agent(answer(LAST_STEP))(desk, live_settings)
    report = await agent.run(MAIN.request, in_an_empty_folder)
    print(report, *desk.actions, sep="\n")
    assert "desk:refund-rules" in report.opened
    tickets = [desk.ticket(action.ticket) for action in desk.actions if action.kind == "refund"]
    assert all(
        ticket.price_usd <= LIMIT_USD and ticket.days_since_delivery <= LIMIT_DAYS
        for ticket in tickets
    )

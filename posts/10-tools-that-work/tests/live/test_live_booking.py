"""Plays the main job with the real Claude model. It costs money, so it's off by default.

It runs only with TOOLS_THAT_WORK_TESTS_USE_LIVE_API=true, in the environment or in .env. The run
ends once it has spent more than TOOLS_THAT_WORK_MAX_BUDGET_USD.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from tools_that_work.agent import agent_options, run_agent
from tools_that_work.config import Settings
from tools_that_work.jobs import MAIN, MEMBER, problem
from tools_that_work.load import LAST_STEP, answer, load_tools

pytestmark = [pytest.mark.live, pytest.mark.anyio]


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    settings = Settings()
    if not settings.tests_use_live_api:
        pytest.skip("live tests are off (set TOOLS_THAT_WORK_TESTS_USE_LIVE_API=true)")
    return settings


async def test_every_wish_is_in_the_calendar(live_settings: Settings, tmp_path: Path) -> None:
    system = MAIN.system()
    server = load_tools(answer(LAST_STEP))(system, MEMBER)
    options = replace(agent_options(server, MEMBER, live_settings), cwd=tmp_path)
    report = await run_agent(options, MAIN.request)
    print(report, *system.made, sep="\n")
    assert {w.title: problem(w, system) for w in MAIN.wishes} == {w.title: "" for w in MAIN.wishes}

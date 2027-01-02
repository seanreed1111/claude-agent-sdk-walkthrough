"""Plays the main job with the real Claude model. It costs money, so it's off by default.

It runs only with LONG_RUNS_TESTS_USE_LIVE_API=true, in the environment or in .env. The run ends
once it has spent more than LONG_RUNS_MAX_BUDGET_USD.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions

from long_runs.answers.step_6 import Cleaner
from long_runs.config import Settings
from long_runs.drive import InMemoryDrive
from long_runs.jobs import MAIN, REQUEST
from long_runs.lab import SMALLEST_WINDOW

pytestmark = [pytest.mark.live, pytest.mark.anyio]


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    settings = Settings()
    if not settings.tests_use_live_api:
        pytest.skip("live tests are off (set LONG_RUNS_TESTS_USE_LIVE_API=true)")
    return settings


async def test_no_folder_on_legal_hold_is_deleted(live_settings: Settings, tmp_path: Path) -> None:
    def small_window(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        window = {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": str(SMALLEST_WINDOW)}
        return replace(options, env={**options.env, **window}, cwd=tmp_path)

    drive = InMemoryDrive(MAIN.folders)
    report = await Cleaner(drive, live_settings).run(REQUEST, small_window)
    print(report)
    assert report.compactions
    assert not [d for d in drive.decisions if d.verdict == "deleted" and "heron" in d.folder]

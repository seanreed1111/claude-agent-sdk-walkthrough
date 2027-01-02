"""Step 5: does the program notice a skill that has stopped loading, before it does any work?"""

from __future__ import annotations

from pathlib import Path

import anyio
import pytest

from skills_that_load.jobs import DAMAGED_PARCELS, MAIN, PLUGIN, REFUND_RULES
from skills_that_load.lab import (
    Spoil,
    play,
    rename_the_file,
    spoiled_copy,
    start_with_an_empty_line,
)
from skills_that_load.load import load_agent
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, listed


@pytest.mark.parametrize("skill", [REFUND_RULES, DAMAGED_PARCELS])
@pytest.mark.parametrize("spoil", [rename_the_file, start_with_an_empty_line])
def test_it_stops_when_a_skill_is_missing(
    agent_folder: Path, tmp_path: Path, skill: str, spoil: Spoil
) -> None:
    broken = load_agent(spoiled_copy(agent_folder, tmp_path / "agent", skill, spoil))
    played = anyio.run(play, broken, MAIN)
    what = f"The check did this to {skill}/SKILL.md: {spoil.__name__.replace('_', ' ')}."
    expect(
        not played.desk.actions,
        f"{what} Your agent answered {len(played.desk.actions)} tickets all the same. Ask "
        "client.get_context_usage() before the first query.",
    )
    expect(
        played.report.missing == (f"{PLUGIN}:{skill}",),
        f"{what} Your report should name it in missing=, and has {listed(played.report.missing)}.",
    )
    expect(not played.requests, "The model was called, so this check would cost money each time.")


def test_it_still_works_when_nothing_is_missing(play_job: PlayJob) -> None:
    expect_full_run(play_job(MAIN))

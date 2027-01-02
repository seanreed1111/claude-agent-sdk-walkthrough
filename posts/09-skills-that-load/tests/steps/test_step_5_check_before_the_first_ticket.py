"""Step 5: does the program notice a skill that has stopped loading, before it does any work?"""

from __future__ import annotations

from functools import partial
from pathlib import Path

import anyio
import pytest

from skills_that_load.jobs import DAMAGED_PARCELS, MAIN, PLUGIN, REFUND_RULES
from skills_that_load.lab import (
    MakeAgent,
    Seal,
    Spoil,
    play,
    rename_the_file,
    spoiled_copy,
    start_with_an_empty_line,
    with_misspelled_names,
    without_the_skill_tool,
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


@pytest.mark.parametrize("change", [without_the_skill_tool, with_misspelled_names])
def test_it_stops_when_an_option_is_wrong(make_agent: MakeAgent, change: Seal) -> None:
    """The files are fine here, so looking at the disk isn't enough."""
    played = anyio.run(partial(play, make_agent, MAIN, change=change))
    what = f"The check changed your options like this: {change.__name__.replace('_', ' ')}."
    ours = {f"{PLUGIN}:{REFUND_RULES}", f"{PLUGIN}:{DAMAGED_PARCELS}"}
    expect(
        not played.desk.actions and not played.requests,
        f"{what} The model wasn't told about any skill, and your agent went to work all the same.",
    )
    expect(
        set(played.report.missing) == ours,
        f"{what} Both skills should be in missing=, and it has {listed(played.report.missing)}.",
    )


def test_it_still_works_when_nothing_is_missing(play_job: PlayJob) -> None:
    expect_full_run(play_job(MAIN))

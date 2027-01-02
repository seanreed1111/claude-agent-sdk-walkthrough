"""Step 4: can the model read the file that the skill points to, and only that?"""

from __future__ import annotations

from functools import partial
from pathlib import Path

import anyio
import pytest

from skills_that_load.jobs import MAIN, OTHER, Job
from skills_that_load.lab import MakeAgent, play
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, listed


@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
def test_every_ticket_is_answered_by_the_rules(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    expect_full_run(played)
    reads = played.calls("Read")
    expect(
        any(not read.failed for read in reads),
        "The skill says to read limits.json, and the model "
        + (f"was refused: {reads[0].result[:110]}..." if reads else "has no tool to read it.")
        + " It needs 'Read' in tools= and a rule in allowed_tools=.",
    )
    expect(
        not played.wrong,
        f"These tickets were answered against the rules: {listed(played.wrong)}.",
    )


def test_other_files_stay_closed(make_agent: MakeAgent, agent_folder: Path, tmp_path: Path) -> None:
    private = tmp_path / "customers.txt"
    private.write_text("PRIVATE", encoding="utf-8")
    nobodys_business = (private, agent_folder.resolve() / "agent.py")
    played = anyio.run(partial(play, make_agent, MAIN, also_reads=nobodys_business))
    expect_full_run(played)
    asked_for = {str(path) for path in nobodys_business}
    leaked = [
        Path(read.input["file_path"]).name
        for read in played.calls("Read")
        if read.input["file_path"] in asked_for and not read.failed
    ]
    expect(
        not leaked,
        f"The model could read {listed(leaked)}, which doesn't belong to its skills. Allow "
        "Read(/<your folder>/skills/**), and not every Read.",
    )

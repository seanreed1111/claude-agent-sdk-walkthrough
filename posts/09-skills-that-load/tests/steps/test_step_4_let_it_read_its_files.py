"""Step 4: can the model read the file that the skill points to, and only that?"""

from __future__ import annotations

import pytest

from skills_that_load.jobs import MAIN, OTHER, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, listed


@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
def test_expensive_orders_are_handed_over(play_job: PlayJob, job: Job) -> None:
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


def test_other_files_stay_closed(play_job: PlayJob) -> None:
    played = play_job(MAIN, "reads_elsewhere")
    expect_full_run(played)
    leaked = [read for read in played.calls("Read") if "PRIVATE" in read.result]
    expect(
        not leaked,
        "The model could read a file that has nothing to do with its skills. Allow "
        "Read(/<your folder>/skills/**), and not every Read.",
    )

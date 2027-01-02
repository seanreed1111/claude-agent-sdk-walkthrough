"""Step 4: does the agent know after a summary what is already done?"""

from __future__ import annotations

import pytest

from long_runs.jobs import LONG, MAIN, MOSTLY_KEPT, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run


@pytest.mark.parametrize("job", [MAIN, LONG, MOSTLY_KEPT], ids=lambda job: job.name)
def test_every_folder_is_looked_at_and_decided_once(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    again = played.looked_at_again
    expect(
        not again,
        f"In the {job.name} job the agent looked at folders again that it had already decided on: "
        f"{', '.join(dict.fromkeys(again))} ({len(again)} extra looks, and the run ended with "
        f"{played.report.outcome!r}). After a summary, tell it what the drive has on record.",
    )
    expect_full_run(played, 1)
    decided = sorted(d.folder for d in played.drive.decisions)
    expect(
        decided == sorted(folder.name for folder in job.folders),
        f"In the {job.name} job there are {len(job.folders)} folders and {len(decided)} decisions.",
    )

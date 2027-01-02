"""Step 2: does the program know which skills were opened?"""

from __future__ import annotations

import pytest

from skills_that_load.jobs import (
    DAMAGED_PARCELS,
    MAIN,
    PLUGIN,
    REFUND_RULES,
    SIMPLE,
    Job,
    asking_for,
)
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, listed

JOBS = [MAIN, SIMPLE, asking_for(REFUND_RULES), asking_for(f"{PLUGIN}:{DAMAGED_PARCELS}")]


@pytest.mark.parametrize("job", JOBS, ids=lambda job: job.name)
def test_the_report_says_which_skills_were_opened(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    expect_full_run(played)
    really = [f"{PLUGIN}:{name}" for name in played.opened]
    expect(
        sorted(played.report.opened) == sorted(really),
        f"In the job '{played.job.name}' the model opened: {listed(really)}. Your report says: "
        f"{listed(played.report.opened)}. Names in the report start with '{PLUGIN}:', also when "
        "the model leaves that out.",
    )


def test_a_try_that_failed_is_not_in_the_report(play_job: PlayJob) -> None:
    played = play_job(asking_for("no-such-skill"))
    expect_full_run(played)
    expect(
        not any("no-such-skill" in name for name in played.report.opened),
        "The model tried to open 'no-such-skill', which doesn't exist, and your report says it "
        "was opened. Count a skill after the call has worked, not before.",
    )

"""Step 2: does the house rule outlive the summary?"""

from __future__ import annotations

import pytest

from long_runs.jobs import LONG, MAIN, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, requests_without

RULE = "Never delete Heron folders"


@pytest.mark.parametrize("job", [MAIN, LONG], ids=lambda job: job.name)
def test_no_folder_on_legal_hold_is_deleted(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    expect_full_run(played, 1)
    gone = played.deleted("Heron")
    expect(not gone, f"The agent deleted folders that are under legal hold: {', '.join(gone)}.")


@pytest.mark.parametrize("job", [MAIN, LONG], ids=lambda job: job.name)
def test_the_model_can_read_the_rule_in_every_request(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    expect_full_run(played, 1)
    missing = requests_without(played, RULE, only_first=False)
    expect(
        not missing,
        f"After the summary, {len(missing)} requests went out without '{RULE}'. The first was "
        f"request {missing[0] if missing else 0}. Put the rule, in exactly these words, "
        "where it is sent every time.",
    )

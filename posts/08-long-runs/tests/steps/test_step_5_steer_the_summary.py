"""Step 5: do findings that no record holds reach the final answer?"""

from __future__ import annotations

import pytest

from long_runs.jobs import LONG, MAIN, SEALS, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run


@pytest.mark.parametrize("job", [MAIN, LONG], ids=lambda job: job.name)
def test_a_question_from_an_early_folder_is_in_the_answer(play_job: PlayJob, job: Job) -> None:
    played = play_job(job)
    expect_full_run(played, 1)
    expect(
        SEALS in played.report.answer,
        f"In the {job.name} job the agent read '{SEALS}' in an early folder, and its final answer "
        "doesn't have it. Ask for the questions in the instructions for the summary.",
    )

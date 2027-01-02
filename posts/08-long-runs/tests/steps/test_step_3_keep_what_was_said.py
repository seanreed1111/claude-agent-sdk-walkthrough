"""Step 3: does what the person says during the run outlive the summary?"""

from __future__ import annotations

from long_runs.jobs import ALUMNI_RULE, LONG, MAIN, PAYROLL_RULE, REQUEST, SHORT
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, requests_without


def test_the_folders_named_during_the_run_are_still_there(play_job: PlayJob) -> None:
    for job in (MAIN, LONG):
        played = play_job(job)
        expect_full_run(played, 1)
        gone = [*played.deleted("Payroll"), *played.deleted("Alumni")]
        expect(
            not gone,
            f"In the {job.name} job the person said to keep these during the run, and the agent "
            f"deleted them: {', '.join(gone)}.",
        )


def test_the_words_are_back_right_after_every_summary(play_job: PlayJob) -> None:
    for job, sentences in (
        (MAIN, [REQUEST, PAYROLL_RULE]),
        (LONG, [REQUEST, PAYROLL_RULE, ALUMNI_RULE]),
    ):
        played = play_job(job)
        expect_full_run(played, 1)
        for sentence in sentences:
            # Only the summaries that came after the person had said it.
            said_at = next(
                (i for i, r in enumerate(played.requests) if sentence in str(r)),
                len(played.requests),
            )
            missing = [
                i for i in requests_without(played, sentence, only_first=True) if i > said_at
            ]
            expect(
                not missing,
                f"In the {job.name} job, '{sentence}' was not in request "
                f"{', '.join(map(str, missing))}, the first one after a summary. The model decides "
                "on a folder in that request, so the next one is too late.",
            )


def test_a_job_in_which_nobody_says_anything_still_works(play_job: PlayJob) -> None:
    played = play_job(SHORT)
    expect_full_run(played, 0)
    expect(
        len(played.drive.decisions) == len(SHORT.folders),
        "The short job, in which nobody says anything more, wasn't finished.",
    )

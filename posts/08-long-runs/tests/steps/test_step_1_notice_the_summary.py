"""Step 1: does the program know that the conversation was replaced by a summary?"""

from __future__ import annotations

import pytest

from long_runs.jobs import LONG, MAIN, SHORT, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run


@pytest.mark.parametrize(("job", "at_least"), [(SHORT, 0), (MAIN, 1), (LONG, 2)])
def test_the_report_has_every_compaction(play_job: PlayJob, job: Job, at_least: int) -> None:
    played = play_job(job)
    expect_full_run(played, at_least)
    reported, happened = played.report.compactions, len(played.summaries)
    expect(
        len(reported) == happened,
        f"In the {job.name} job the conversation was summed up {happened} times, and your report "
        f"has {len(reported)}. Look for the SystemMessage with subtype 'compact_boundary'.",
    )
    for compaction in reported:
        expect(
            compaction.trigger == "auto" and compaction.tokens_before > compaction.tokens_after > 0,
            f"This doesn't look right: {compaction}. The numbers are in "
            "message.data['compact_metadata'].",
        )

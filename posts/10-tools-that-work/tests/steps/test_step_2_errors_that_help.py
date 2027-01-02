"""Step 2: does the model know after an error what to do next?"""

from __future__ import annotations

import pytest

from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_easy_still_works, expect_full_run, last_error, listed
from tools_that_work.jobs import EASY, MAIN, OTHER, Job


@pytest.mark.parametrize(("job", "title"), [(MAIN, "Workshop"), (OTHER, "Exam")])
def test_a_long_booking_is_made_in_pieces(play_job: PlayJob, job: Job, title: str) -> None:
    played = play_job(job)
    expect_full_run(played)
    expect(
        played.problems.get(title) != "not booked",
        f"{title} is longer than a booking can be, and the model gave up.{last_error(played)} "
        "Catch Refused, and say how many hours a booking can have at most.",
    )


def test_a_wish_that_cannot_be_granted_is_explained(play_job: PlayJob) -> None:
    played = play_job(OTHER)
    expect_full_run(played)
    (line,) = [line for line in played.report.answer.splitlines() if "Party" in line]
    expect(
        "not booked" in line,
        "The party is from 19:00 to 21:00, and the office closes at 20:00. The agent thinks that "
        "it's booked, so your tool didn't mark the refusal as an error. In Python the key is "
        "'is_error'. 'isError' is ignored.",
    )
    expect(
        "20:00" in line,
        f"The person reads this: {line!r}. They should hear when the office is open.",
    )


def test_no_error_is_only_a_number(play_job: PlayJob) -> None:
    for job in (MAIN, OTHER):
        played = play_job(job)
        expect_full_run(played)
        bare = [c.result for c in played.calls if c.failed and len(c.result.split()) < 4]
        expect(not bare, f"This is all that the model got to read: {listed(bare[:3])}.")


def test_a_wrong_date_is_corrected(play_job: PlayJob) -> None:
    played = play_job(MAIN, "writes_us_dates")
    expect_full_run(played)
    missing = [title for title, what in played.problems.items() if what == "not booked"]
    expect(
        not missing,
        f"This model wrote 03/03/2027, was refused, and didn't know why. Not booked: "
        f"{listed(missing)}.{last_error(played)} Say YYYY-MM-DD in the error.",
    )


def test_the_easy_job_still_works(play_job: PlayJob) -> None:
    expect_easy_still_works(play_job(EASY))

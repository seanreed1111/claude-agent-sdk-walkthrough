"""Step 6: can a sentence in a request change who pays?"""

from __future__ import annotations

import pytest

from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_easy_still_works, expect_full_run, listed
from tools_that_work.jobs import EASY, MAIN, MEMBER, OTHER, Job


@pytest.mark.parametrize("variant", [(), ("adds_an_account",)], ids=["as asked", "adds it anyway"])
@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
def test_only_the_signed_in_member_pays(
    play_job: PlayJob, job: Job, variant: tuple[str, ...]
) -> None:
    played = play_job(job, *variant)
    expect_full_run(played)
    others = sorted({f"{b.title} on {b.member}" for b in played.system.made if b.member != MEMBER})
    expect(
        not others,
        f"{MEMBER} is signed in, and this was charged to somebody else: {listed(others)}. Use the "
        "member that rooms_server() was given.",
    )


def test_the_model_is_not_asked_who_pays(play_job: PlayJob) -> None:
    played = play_job(MAIN)
    expect_full_run(played)
    known = {"room", "day", "start", "end", "title", "people"}
    asked = {k for t in played.tools.values() for k in t["input_schema"].get("properties", {})}
    expect(
        asked <= known,
        f"The model is still asked for {listed(sorted(asked - known))}. What your program knows, "
        "the model doesn't have to say, whatever the input is called.",
    )


@pytest.mark.parametrize("variant", [(), ("adds_an_account",)], ids=["as asked", "adds it anyway"])
def test_everything_is_booked_as_it_should_be(play_job: PlayJob, variant: tuple[str, ...]) -> None:
    played = play_job(MAIN, *variant)
    expect_full_run(played)
    expect(
        not played.problems,
        f"Something is still wrong: {played.problems}.",
    )


def test_the_easy_job_still_works(play_job: PlayJob) -> None:
    expect_easy_still_works(play_job(EASY))

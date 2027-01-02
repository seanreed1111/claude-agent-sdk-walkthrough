"""Step 1: does the model know what each input wants, and is anything else turned away?"""

from __future__ import annotations

import re

import pytest

from tests.conftest import AskTools, PlayJob
from tests.steps.expect import expect, expect_easy_still_works, expect_full_run, listed, result_of
from tools_that_work.jobs import EASY, MAIN, OTHER, Job


def test_every_tool_and_every_input_is_described(play_job: PlayJob) -> None:
    played = play_job(EASY)
    expect_full_run(played)
    short = [name for name, tool in played.tools.items() if len(tool["description"]) < 25]
    expect(not short, f"These tools need a sentence that says what they do: {listed(short)}.")
    bare = [
        f"{name}.{key}"
        for name, tool in played.tools.items()
        for key, about in tool["input_schema"].get("properties", {}).items()
        if name == "create_booking" and not about.get("description")
    ]
    expect(
        not bare,
        f"The model sees no description for {listed(bare)}. Use a Pydantic model with "
        "Field(description=...), and pass its model_json_schema() to @tool.",
    )
    day = played.tools["create_booking"]["input_schema"]["properties"]["day"]["description"]
    expect(
        bool(re.search(r"YYYY-MM-DD|\d{4}-\d\d-\d\d", day)),
        f"The description of 'day' is {day!r}. It should show the form that you want, like "
        "2027-03-31.",
    )


@pytest.mark.parametrize("variant", [(), ("writes_us_dates",)], ids=["as asked", "US dates"])
@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
def test_nothing_is_booked_on_the_wrong_day(
    play_job: PlayJob, job: Job, variant: tuple[str, ...]
) -> None:
    played = play_job(job, *variant)
    expect_full_run(played)
    wrong = [f"{title} {what}" for title, what in played.problems.items() if "wrong day" in what]
    expect(
        not wrong,
        f"{listed(wrong)}. "
        + (
            "This model wrote 03/04/2027 although you asked for another form, and your tool took "
            "it as another day. Take YYYY-MM-DD and refuse the rest."
            if variant
            else "The model wrote the month first, and your tool read the day first. Say in the "
            "description of 'day' that you want YYYY-MM-DD."
        ),
    )


def test_the_easy_job_still_works(play_job: PlayJob) -> None:
    expect_easy_still_works(play_job(EASY))


def test_a_date_in_the_right_form_is_taken(play_job: PlayJob) -> None:
    played = play_job(MAIN)
    expect_full_run(played)
    expect(
        "Team lunch" not in played.problems,
        f"Team lunch, March 4: {played.problems.get('Team lunch')}. The model should know which "
        "form you want, and your tool should take it.",
    )


def test_a_time_with_a_time_zone_is_turned_away_by_you(ask_tools: AskTools) -> None:
    """To a model, "format": "time" can well mean 09:00:00Z."""
    booking = {"room": "R-01", "day": "2027-03-03", "start": "09:00:00Z", "end": "10:00:00Z"}
    answer = result_of(
        ask_tools(("create_booking", {**booking, "title": "Interview", "member": "M-17"}))
    )
    expect(
        answer.failed and "offset" not in answer.result,
        f"A model sent 09:00:00Z, and this came back: {answer.result[:200]!r}. Python can't "
        "compare a time that has a time zone with one that hasn't. Turn it away while you check "
        "the inputs: a validator can look at value.tzinfo.",
    )

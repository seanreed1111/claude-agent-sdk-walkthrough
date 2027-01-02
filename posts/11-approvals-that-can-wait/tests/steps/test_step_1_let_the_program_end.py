"""Step 1: the payment waits on disk, and the program doesn't wait at all."""

from __future__ import annotations

from approvals_that_wait.jobs import EASY, MAIN, REFUSED, text
from approvals_that_wait.what_was_sent import GOES_ON, prompts
from tests.conftest import PlayJob
from tests.steps.expect import (
    expect,
    expect_full_run,
    expect_right_money,
    listed,
    questions,
    said,
)


def test_the_easy_job_still_works(play_job: PlayJob) -> None:
    played = play_job(EASY)
    expect_full_run(played)
    expect_right_money(played, "Laptop", "Even with an owner who answers at once.")


def test_the_program_ends_by_itself(play_job: PlayJob) -> None:
    played = play_job(MAIN)
    expect_full_run(played)
    waiting = [event.day for event in played.events if "still waiting" in event.what]
    expect(
        not waiting,
        f"On {listed(f'{day:%A}' for day in waiting)} your program was still waiting when the "
        'machine restarted. Return "defer" from a PreToolUse hook, and the run ends by itself.',
    )


def test_an_answer_that_comes_later_is_used(play_job: PlayJob) -> None:
    played = play_job(MAIN)
    expect_full_run(played)
    expect_right_money(
        played,
        "Laptop",
        "The owner said yes on Monday evening. In resume(), go on with the session and send no "
        "prompt. The same call then runs through your hook again.",
    )


def test_resume_sends_no_prompt(play_job: PlayJob) -> None:
    played = play_job(REFUSED)
    expect_full_run(played)
    mail = text(REFUSED.mails[0])
    others = [words for words in prompts(played.requests[-1]) if words not in (mail, GOES_ON)]
    expect(
        not others,
        f"In resume(), the model got a prompt: {listed(others)}. Send none, with a generator that "
        "yields nothing. A prompt can make the SDK drop the call that waits.",
    )


def test_a_small_payment_does_not_bother_the_owner(play_job: PlayJob) -> None:
    played = play_job(MAIN)
    expect_full_run(played)
    expect_right_money(played, "Coffee", "Up to LIMIT, the hook should allow it.")
    expect(not questions(played, "Coffee"), "The owner was asked about 40 dollars for coffee.")


def test_a_no_reaches_the_agent_with_its_reason(play_job: PlayJob) -> None:
    played = play_job(REFUSED)
    expect_full_run(played)
    expect_right_money(played, "Statue", "A no has to end in a deny.")
    words = said(played, "Statue")
    expect(
        "didn't order" in words,
        f"The owner said 'I didn't order this.', and the agent says {words!r}. Hand the reason "
        "over as permissionDecisionReason, because the model reads it.",
    )

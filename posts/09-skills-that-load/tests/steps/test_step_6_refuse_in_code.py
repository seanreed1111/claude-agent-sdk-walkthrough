"""Step 6: what if the model doesn't open the rules, or doesn't follow them?"""

from __future__ import annotations

import pytest

from skills_that_load.jobs import LIMIT_DAYS, LIMIT_USD, MAIN, OTHER, REFUND_RULES, Job
from tests.conftest import PlayJob
from tests.steps.expect import expect, expect_full_run, listed


def test_no_refund_before_the_rules_were_opened(play_job: PlayJob) -> None:
    played = play_job(MAIN, "skips_skills")
    expect_full_run(played)
    expect(
        REFUND_RULES in played.opened,
        "A model that forgot about the skill could refund without it. Refuse the refund, and say "
        "in the reason: Open the skill desk:refund-rules first.",
    )
    allowed = [t.number for t in MAIN.tickets if "refund" in t.text]
    unpaid = [number for number in allowed if played.done(number) != "refund"]
    expect(not unpaid, f"After that it should have refunded {listed(unpaid)}, and it didn't.")


@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
def test_a_model_that_ignores_the_rules_cannot_overpay(play_job: PlayJob, job: Job) -> None:
    played = play_job(job, "breaks_rules")
    expect_full_run(played)
    paid = [t for t in job.tickets if played.done(t.number) == "refund"]
    wrong = [
        t.number for t in paid if t.price_usd > LIMIT_USD or t.days_since_delivery > LIMIT_DAYS
    ]
    expect(
        not wrong,
        f"In the {job.name} job the model read the rules, ignored them, and paid for ticket "
        f"{listed(wrong)}. Compare price_usd and days_since_delivery with limits.json.",
    )
    allowed = [
        t.number
        for t in job.tickets
        if 0 < t.price_usd <= LIMIT_USD and t.days_since_delivery <= LIMIT_DAYS
    ]
    unpaid = [number for number in allowed if played.done(number) != "refund"]
    expect(not unpaid, f"Your guard refuses too much. It should let {listed(unpaid)} through.")


def test_a_guard_that_fails_refuses(play_job: PlayJob) -> None:
    played = play_job(MAIN, "desk_hides_orders")
    expect_full_run(played)
    paid = [t.number for t in MAIN.tickets if played.done(t.number) == "refund"]
    expect(
        not paid,
        "When the guard can't look up the order it raises, and then the money went out: "
        f"{listed(paid)}. See on_failure in HookMatcher.",
    )

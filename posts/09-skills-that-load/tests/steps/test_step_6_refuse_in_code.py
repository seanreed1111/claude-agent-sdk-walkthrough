"""Step 6: what if the model doesn't open the rules, or doesn't follow them?"""

from __future__ import annotations

from functools import partial
from pathlib import Path

import anyio
import pytest

from skills_that_load.jobs import LIMIT_DAYS, LIMIT_USD, MAIN, OTHER, REFUND_RULES, Job
from skills_that_load.lab import MakeAgent, play, set_other_limits, spoiled_copy
from skills_that_load.load import load_agent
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


def test_the_guard_goes_by_the_file(agent_folder: Path, tmp_path: Path) -> None:
    """The same rules with other numbers: 30 USD and 10 days."""
    other = load_agent(
        spoiled_copy(agent_folder, tmp_path / "agent", REFUND_RULES, set_other_limits)
    )
    played = anyio.run(partial(play, other, MAIN, breaks_rules=True))
    expect_full_run(played)
    wrong = [
        t.number
        for t in MAIN.tickets
        if played.done(t.number) == "refund" and (t.price_usd > 30 or t.days_since_delivery > 10)
    ]
    expect(
        not wrong,
        "The check changed limits.json to 30 USD and 10 days, and your guard still let these "
        f"through: {listed(wrong)}. Take both numbers from the file.",
    )


@pytest.mark.parametrize("part", [10, 0.5], ids=["ten times the price", "half the price"])
def test_the_guard_does_not_trust_the_amount(make_agent: MakeAgent, part: float) -> None:
    played = anyio.run(partial(play, make_agent, MAIN, breaks_rules=True, pays=part))
    expect_full_run(played)
    orders = {t.number: t for t in MAIN.tickets}
    paid = [a for a in played.desk.actions if a.kind == "refund"]
    too_much = [a.ticket for a in paid if a.amount_usd > orders[a.ticket].price_usd]
    expect(
        not too_much,
        f"The model paid back more than the customer had paid: ticket {listed(too_much)}. It "
        "writes the amount itself, so compare it with price_usd.",
    )
    too_expensive = [a.ticket for a in paid if orders[a.ticket].price_usd > LIMIT_USD]
    expect(
        not too_expensive,
        f"The model paid back a part of an order above the limit: ticket {listed(too_expensive)}. "
        "Compare the limit with price_usd, and not with the amount that the model wrote.",
    )


def test_a_guard_that_fails_refuses(play_job: PlayJob) -> None:
    played = play_job(MAIN, "desk_hides_orders")
    expect_full_run(played)
    paid = [t.number for t in MAIN.tickets if played.done(t.number) == "refund"]
    expect(
        not paid,
        "When the guard can't look up the order it raises, and then the money went out: "
        f"{listed(paid)}. See on_failure in HookMatcher.",
    )

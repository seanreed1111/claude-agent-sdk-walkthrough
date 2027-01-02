"""The help desk and the two skills, without an agent."""

from __future__ import annotations

import json

import pytest

from skills_that_load.desk import Action, InMemoryDesk, NotPossible
from skills_that_load.jobs import (
    DAMAGED_PARCELS,
    LIMIT_DAYS,
    LIMIT_USD,
    MAIN,
    REFUND_RULES,
    right_action,
)
from skills_that_load.load import LAST_STEP, answer

pytestmark = pytest.mark.anyio


async def test_it_writes_down_every_action_once() -> None:
    desk = InMemoryDesk(MAIN.tickets)
    await desk.act(Action(1, "refund", 40))
    with pytest.raises(NotPossible, match="has been dealt with"):
        await desk.act(Action(1, "refund", 40))
    with pytest.raises(NotPossible, match="no ticket 99"):
        await desk.act(Action(99, "refund", 40))
    assert desk.actions == (Action(1, "refund", 40),)
    assert desk.open_tickets() == [2, 3, 4, 5, 6, 7]


async def test_the_model_can_read_everything_the_rules_need() -> None:
    text = await InMemoryDesk(MAIN.tickets).read(2)
    assert text == (
        "Ticket: 2\nCustomer: Can I have my money back for the kettle?\nPrice: 80 USD\n"
        "Delivered: 63 days ago\nPhoto: no"
    )


def test_what_the_shop_rules_say_about_the_main_job() -> None:
    assert [right_action(ticket) for ticket in MAIN.tickets] == [
        "refund", "voucher", "reply", "hand_over", "reply", "refund", "reply",
    ]  # fmt: skip


@pytest.mark.parametrize("step", range(LAST_STEP + 1))
def test_the_lab_judges_by_the_same_limits_as_the_skill(step: int) -> None:
    skills = answer(step) / "skills"
    limits = json.loads((skills / REFUND_RULES / "limits.json").read_text(encoding="utf-8"))
    assert limits == {"refund_limit_usd": LIMIT_USD, "refund_days": LIMIT_DAYS}
    text = (skills / REFUND_RULES / "SKILL.md").read_text(encoding="utf-8")
    assert str(LIMIT_DAYS) not in text and str(LIMIT_USD) not in text  # only the file has them
    assert (skills / DAMAGED_PARCELS / "SKILL.md").exists()

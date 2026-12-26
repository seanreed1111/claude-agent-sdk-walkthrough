"""Choice 7. What ends a run that goes wrong, and which model is running?"""

from __future__ import annotations

import pytest
from claude_agent_sdk import ProcessError

from read_a_run.audit_model import StuckModel
from tests.helpers import just_talk, run, run_all

pytestmark = pytest.mark.anyio


async def test_zero_turns_means_no_limit() -> None:
    ran = await run_all(
        {
            "0": lambda: run(StuckModel, max_turns=0),
            "5": lambda: run(StuckModel, max_turns=5),
        }
    )
    assert {name: (len(r.requests), r.result.subtype) for name, r in ran.items()} == {
        "0": (40, "success"),
        "5": (5, "error_max_turns"),
    }


async def test_a_zero_budget_stops_the_program_at_startup() -> None:
    with pytest.raises(ProcessError):
        await run(just_talk, max_budget_usd=0)


async def test_the_budget_is_checked_after_each_response() -> None:
    ran = await run(StuckModel, max_budget_usd=0.0001)
    assert ran.result.subtype == "error_max_budget_usd"
    assert len(ran.requests) == 1
    assert (ran.result.total_cost_usd or 0) > 0.0001


async def test_what_the_moving_names_mean_in_this_version() -> None:
    ran = await run_all(
        {
            "left out": lambda: run(just_talk),
            "opus": lambda: run(just_talk, model="opus"),
            "sonnet": lambda: run(just_talk, model="sonnet"),
            "full name": lambda: run(just_talk, model="claude-sonnet-5-5"),
        }
    )
    assert {name: r.requests[0]["model"] for name, r in ran.items()} == {
        "left out": "claude-opus-5-5",
        "opus": "claude-opus-5-5",
        "sonnet": "claude-sonnet-5-5",
        "full name": "claude-sonnet-5-5",
    }

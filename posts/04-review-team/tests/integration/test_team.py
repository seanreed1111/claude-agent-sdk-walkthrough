"""One run per specialist, led by an agent with typed tools or by Python code."""

from __future__ import annotations

import json
import time
from typing import Any

import pytest

from tests.fakes import Cast, tool_results
from tests.integration.conftest import ReviewHarness
from tests.scripted_api import Block, call, say
from tests.scripts import CHANGES, SECURITY, USAGE, USE, failed, files, good_team, review

pytestmark = pytest.mark.anyio


def ask(role: str, package: str = "jinja2") -> Block:
    return call(f"mcp__team__ask_{role}", package=package)


async def test_python_runs_the_whole_review_without_a_supervisor_model(
    harness: ReviewHarness,
) -> None:
    cast = Cast(**good_team())
    run = await harness.run("python", cast)
    assert run.code == 0 and "supervisor" not in cast.requests
    assert "change_code_first (severity medium)" in run.output
    assert "order_emails.py:8: from jinja2 import Environment, contextfilter" in run.output


async def test_python_does_not_ask_about_usage_when_nothing_breaks(harness: ReviewHarness) -> None:
    cast = Cast(**good_team(changes=files("changes", CHANGES | {"breaking": []})))
    run = await harness.run("python", cast)
    assert "usage" not in cast.requests and "3.1.6: upgrade" in run.output


async def test_an_agent_can_lead_through_typed_tools(harness: ReviewHarness) -> None:
    cast = Cast(
        [
            [ask("security"), ask("changes")],
            [ask("usage")],
            [review("upgrade")],
            [review("change_code_first")],
        ],
        **good_team(),
    )
    run = await harness.run("tools", cast)
    assert run.code == 0 and "change_code_first (severity medium)" in run.output
    seen = tool_results(cast.requests["supervisor"][-1])
    answers = [json.loads(text) for text in seen[:3]]  # plain JSON, nothing around it
    assert {answer["status"] for answer in answers} == {"done"}
    assert "the reports don't support 'upgrade'" in seen[3]


async def test_three_bad_calls_in_a_row_are_the_last(harness: ReviewHarness) -> None:
    wrong = call("mcp__team__ask_security", package="jinja2", urgent=True)
    cast = Cast([[wrong], [wrong], [wrong], [ask("security")], [say("done")]], **good_team())
    await harness.run("tools", cast)
    assert set(cast.requests) == {"supervisor"}
    answers = tool_results(cast.requests["supervisor"][-1])
    assert "urgent: Extra inputs are not permitted" in answers[1]
    assert "No more tries" in answers[2] and "No more tries" in answers[3]


async def test_calls_in_one_turn_run_side_by_side(harness: ReviewHarness) -> None:
    started: dict[str, float] = {}

    def slow(role: str, outcome: dict[str, Any]) -> Any:
        def play(prompt, turn):
            if turn == 0:
                started[role] = time.monotonic()
                time.sleep(1)
            return files(role, outcome)(prompt, turn)

        return play

    cast = Cast(
        [[ask("security"), ask("changes")], [say("done")]],
        **good_team(security=slow("security", SECURITY), changes=slow("changes", CHANGES)),
    )
    await harness.run("tools", cast)
    assert abs(started["security"] - started["changes"]) < 0.9


async def test_an_invalid_answer_goes_back_before_the_run_ends(harness: ReviewHarness) -> None:
    made_up = USAGE | {"uses": [USE | {"line": 3}]}
    cast = Cast(**good_team(usage=files("usage", {"status": "done"}, made_up, USAGE)))
    run = await harness.run("python", cast)
    problems = tool_results(cast.requests["usage"][-1])
    assert "outcome.done.package: Field required" in problems[1]
    assert "order_emails.py line 3 does not read" in problems[2]
    assert "usage(jinja2): done" in run.output


@pytest.mark.parametrize(
    ("script", "kind", "settings"),
    [
        (files("security", *[{"status": "fine"}] * 9), "invalid_report", {}),
        (lambda prompt, turn: [say("All fine!")], "no_report", {}),
        (
            lambda prompt, turn: [
                call("mcp__sources__advisories", package="jinja2", pinned="3.0.3", target="3.1.6")
            ],
            "turn_limit",
            {"specialist_max_turns": 3},
        ),
        (
            lambda prompt, turn: [
                call("mcp__sources__advisories", package="jinja2", pinned="3.0.3", target="3.1.6")
            ],
            "budget",
            {"specialist_max_budget_usd": 0.0005},
        ),
    ],
)
async def test_every_bad_ending_becomes_a_lost_report(harness, script, kind, settings) -> None:
    run = await harness.run("python", Cast(**good_team(security=script)), **settings)
    assert f"security(jinja2): lost, {kind}" in run.output
    assert run.output.count("security(jinja2): asked") == 1
    assert "(severity unknown)" in run.output


async def test_an_api_error_is_retried_once(harness: ReviewHarness) -> None:
    cast = Cast(**good_team(security=lambda prompt, turn: 400))
    run = await harness.run("python", cast)
    assert run.output.count("security(jinja2): lost, api_error") == 2


async def test_a_slow_specialist_is_cut_off(harness: ReviewHarness) -> None:
    def stuck(prompt, turn):
        time.sleep(4)
        return [say("late")]

    run = await harness.run(
        "python", Cast(**good_team(security=stuck)), specialist_timeout_seconds=2.5
    )
    assert run.output.count("security(jinja2): lost, timed_out") == 2
    # Nobody knows what those two runs cost, so each counts with its whole budget.
    assert "cost: at most $0.50" in run.output


async def test_the_program_never_reads_secrets_for_a_specialist(harness: ReviewHarness) -> None:
    def nosy(prompt, turn):
        if turn == 0:
            return [call("Read", file_path=str(harness.project / ".env"))]
        return files("usage", USAGE)(prompt, turn - 1)

    cast = Cast(**good_team(usage=nosy))
    await harness.run("python", cast)
    assert ".env may hold secrets" in tool_results(cast.requests["usage"][1])[0]
    assert "FAKEFAKEFAKE-never" not in json.dumps(cast.requests)


async def test_a_reported_failure_is_an_answer_too(harness: ReviewHarness) -> None:
    cast = Cast(**good_team(changes=files("changes", failed("source_too_large"))))
    run = await harness.run("python", cast)
    assert run.output.count("changes(jinja2): asked") == 1
    assert "3.1.6: hold" in run.output
    assert "changes: source_too_large: PyPI timed out." in run.output

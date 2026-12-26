"""The agent supervisor and its subagents, through the real CLI."""

from __future__ import annotations

import json
import time
from typing import Any

import pytest

from dep_doctor.sources import SourceNotFound, SourceUnavailable
from tests.fakes import Cast, FakeSources, tool_results
from tests.integration.conftest import ReviewHarness
from tests.scripted_api import call, say
from tests.scripts import (
    BREAKING,
    CHANGES,
    SECURITY,
    USAGE,
    USE,
    delegate,
    failed,
    files,
    good_team,
    review,
)

pytestmark = pytest.mark.anyio
ASK_BOTH = [delegate("security"), delegate("changes")]
WORKING = [call("Glob", pattern="**/*.py")]


async def test_the_whole_review(harness: ReviewHarness) -> None:
    cast = Cast([ASK_BOTH, [delegate("usage")], [review("change_code_first")]], **good_team())
    run = await harness.run("subagents", cast)
    assert run.code == 0
    assert "jinja2     3.0.3 -> 3.1.6: change_code_first (severity medium)" in run.output
    assert "order_emails.py:8: from jinja2 import Environment, contextfilter" in run.output
    # The supervisor read the program's record, not what the subagent said last.
    seen = tool_results(cast.requests["supervisor"][-1])
    assert all('"status":"done"' in text for text in seen)
    assert not any("filed" in text for text in seen)


# --- what goes in ---------------------------------------------------------------------------


async def test_a_specialist_gets_a_complete_task_and_its_own_prompt(harness: ReviewHarness) -> None:
    cast = Cast([ASK_BOTH, [delegate("usage")], [review("change_code_first")]], **good_team())
    await harness.run("subagents", cast)
    first = cast.requests["usage"][0]
    task = json.loads(first["messages"][0]["content"])["task"]
    assert task == {"package": "jinja2", "breaking": [BREAKING], "focus": None}
    assert "You lead a team" not in json.dumps(first)


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (call("Agent", description="x", subagent_type="security", prompt="Check jinja2."), "JSON"),
        (delegate("security", urgent=True), "urgent: Extra inputs are not permitted"),
        (delegate("security", "left-pad"), "left-pad is not under review"),
        (delegate("usage"), "ask the changes specialist first"),
        (delegate("general-purpose"), "subagent_type must be one of"),
        (delegate("fork"), "subagent_type must be one of"),
        (call("Agent", description="x", prompt="{}"), "subagent_type must be one of"),
        (call("Read", file_path="pyproject.toml"), "Read is not one of your tools"),
    ],
)
async def test_a_bad_assignment_never_starts_a_subagent(harness, bad, reason) -> None:
    cast = Cast([[bad], [say("I give up")]], **good_team())
    run = await harness.run("subagents", cast)
    assert set(cast.requests) == {"supervisor"}
    assert reason in tool_results(cast.requests["supervisor"][1])[0]
    assert run.code == 1 and "jinja2     3.0.3 -> 3.1.6: hold" in run.output


async def test_three_bad_calls_in_a_row_are_the_last(harness: ReviewHarness) -> None:
    prose = call("Agent", description="x", subagent_type="security", prompt="Check jinja2.")
    good = delegate("security")
    nothing_breaks = files("changes", CHANGES | {"breaking": []})
    cast = Cast(
        [[prose], [prose], [prose], [good], [delegate("changes")], [review("upgrade", "unknown")]],
        **good_team(changes=nothing_breaks),
    )
    run = await harness.run("subagents", cast)
    answers = tool_results(cast.requests["supervisor"][-1])
    assert "Invalid JSON" in answers[1]
    assert "No more tries for security" in answers[2]
    assert "No more tries for security" in answers[3]
    assert "security" not in cast.requests
    # The review can still be finished. It just can't claim to know the severity.
    assert run.code == 0 and "3.1.6: upgrade (severity unknown)" in run.output


async def test_a_call_that_makes_no_sense_counts_as_a_try_too(harness: ReviewHarness) -> None:
    too_early = delegate("usage")
    cast = Cast([[too_early]] * 4, **good_team())
    await harness.run("subagents", cast)
    answers = tool_results(cast.requests["supervisor"][-1])
    assert "ask the changes specialist first" in answers[1]
    assert "No more tries for usage" in answers[2] and "No more tries" in answers[3]


async def test_the_supervisor_cannot_change_the_specialists_model(harness: ReviewHarness) -> None:
    ask = delegate("security")
    ask["input"]["model"] = "opus"
    cast = Cast([[ask], [say("done")]], **good_team())
    await harness.run("subagents", cast, specialist_model="claude-fable-5-2")
    assert cast.requests["security"][0]["model"] == "claude-fable-5-2"


async def test_subagents_in_one_turn_run_side_by_side(harness: ReviewHarness) -> None:
    started: dict[str, float] = {}

    def slow(role: str, outcome: dict[str, Any]) -> Any:
        def play(prompt, turn):
            if turn == 0:
                started[role] = time.monotonic()
                time.sleep(1)
            return files(role, outcome)(prompt, turn)

        return play

    cast = Cast(
        [ASK_BOTH, [say("done")]],
        **good_team(security=slow("security", SECURITY), changes=slow("changes", CHANGES)),
    )
    await harness.run("subagents", cast)
    assert abs(started["security"] - started["changes"]) < 0.9


async def test_a_crash_in_the_guard_lets_nothing_through(harness, monkeypatch) -> None:
    def broken(*args):
        raise RuntimeError("a bug")

    monkeypatch.setattr("dep_doctor.handoffs.tool_problem", broken)
    cast = Cast([ASK_BOTH, [say("done")]], **good_team())
    run = await harness.run("subagents", cast)
    assert set(cast.requests) == {"supervisor"} and run.code == 1


# --- what comes back ------------------------------------------------------------------------


async def test_an_invalid_report_goes_back_with_a_useful_message(harness: ReviewHarness) -> None:
    incomplete = {"status": "done", "package": "jinja2"}
    cast = Cast(
        [[delegate("security")], [say("done")]],
        **good_team(security=files("security", incomplete, SECURITY)),
    )
    run = await harness.run("subagents", cast)
    message = tool_results(cast.requests["security"][2])[-1]
    assert "outcome.done.severity: Field required" in message
    assert "'failed' was expected" not in message
    assert "security(jinja2): done" in run.output


async def test_a_line_that_does_not_exist_is_not_accepted(harness: ReviewHarness) -> None:
    made_up = USAGE | {"uses": [USE | {"line": 3}]}
    cast = Cast(
        [ASK_BOTH, [delegate("usage")], [review("change_code_first")]],
        **good_team(usage=files("usage", made_up, USAGE)),
    )
    run = await harness.run("subagents", cast)
    assert "usage(jinja2): sent back: order_emails.py line 3 does not read" in run.output
    assert run.code == 0


async def test_only_the_usage_specialist_reads_files_and_never_secrets(harness) -> None:
    def nosy(prompt, turn):
        reads = [call("Read", file_path=str(harness.project / name)) for name in (".env",)]
        return reads if turn == 0 else files("usage", USAGE)(prompt, turn - 1)

    cast = Cast(
        [ASK_BOTH, [delegate("usage")], [review("change_code_first")]],
        **good_team(usage=nosy),
    )
    await harness.run("subagents", cast)
    assert ".env may hold secrets" in tool_results(cast.requests["usage"][1])[0]
    assert "FAKEFAKEFAKE-never" not in json.dumps(cast.requests)
    offered = [tool["name"] for tool in cast.requests["security"][0]["tools"]]
    assert "Read" not in offered and "Agent" not in offered


# --- failures a specialist reports ----------------------------------------------------------


async def test_a_reported_failure_reaches_the_supervisor_as_data(harness: ReviewHarness) -> None:
    def honest(prompt, turn):
        if turn == 0:
            return [call("mcp__sources__changelog", package="jinja2", pinned="3.0.3", target="3.1")]
        return files("changes", failed("source_not_found"))(prompt, turn - 1)

    cast = Cast(
        [ASK_BOTH, [delegate("changes")], [review("upgrade")], [review("hold")]],
        **good_team(changes=honest),
    )
    sources = FakeSources({"jinja2": SourceNotFound("no changelog")})
    run = await harness.run("subagents", cast, sources)
    assert "source_not_found: no changelog" in tool_results(cast.requests["changes"][1])[0]
    answers = tool_results(cast.requests["supervisor"][-1])
    assert '"kind":"source_not_found"' in answers[1] and '"next_step":"give_up"' in answers[1]
    assert "asking again would fail the same way" in answers[2]
    assert "the reports don't support 'upgrade', only 'hold'" in answers[3]
    assert run.code == 0 and "3.1.6: hold" in run.output


async def test_a_failed_look_up_cannot_become_a_finding(harness: ReviewHarness) -> None:
    nothing_found: dict[str, Any] = CHANGES | {"breaking": []}
    cast = Cast(
        [[delegate("changes")], [say("done")]],
        **good_team(changes=files("changes", nothing_found, failed("source_unavailable"))),
    )
    sources = FakeSources({"jinja2": SourceUnavailable("timeout")})
    run = await harness.run("subagents", cast, sources)
    assert "sent back: you have no answer from your tool for jinja2" in run.output
    assert "changes: source_unavailable" in run.output


async def test_a_temporary_failure_may_be_retried_once(harness: ReviewHarness) -> None:
    down = files("changes", failed("source_unavailable"))
    cast = Cast(
        [[delegate("changes")], [delegate("changes")], [delegate("changes")], [say("done")]],
        **good_team(changes=down),
    )
    sources = FakeSources({"jinja2": SourceUnavailable("timeout")})
    run = await harness.run("subagents", cast, sources)
    assert run.output.count("changes(jinja2): asked") == 2
    assert "already tried 2 times" in tool_results(cast.requests["supervisor"][-1])[-1]


# --- failures nobody reports ----------------------------------------------------------------


async def test_silence_becomes_a_lost_report(harness: ReviewHarness) -> None:
    cast = Cast(
        [[delegate("security")], [say("done")]],
        **good_team(security=lambda prompt, turn: [say("All looks fine!")]),
    )
    run = await harness.run("subagents", cast)
    assert len(cast.requests["security"]) == 4  # the first answer and three reminders
    answer = tool_results(cast.requests["supervisor"][-1])[0]
    assert '"status":"lost","kind":"no_report"' in answer and "looks fine" not in answer
    assert "security: no_report" in run.output


async def test_three_invalid_tries_becomes_a_lost_report(harness: ReviewHarness) -> None:
    cast = Cast(
        [[delegate("security")], [say("done")]],
        **good_team(security=files("security", *[{"status": "fine"}] * 9)),
    )
    run = await harness.run("subagents", cast)
    assert run.output.count("sent back") == 3
    assert "Last problem: outcome: Input tag" in run.output
    assert "security(jinja2): lost, invalid_report" in run.output


async def test_the_turn_limit_becomes_a_lost_report(harness: ReviewHarness) -> None:
    cast = Cast(
        [ASK_BOTH, [delegate("usage")], [say("done")]],
        **good_team(usage=lambda prompt, turn: WORKING),
    )
    run = await harness.run("subagents", cast, specialist_max_turns=3)
    assert len(cast.requests["usage"]) == 3
    assert "usage(jinja2): lost, turn_limit" in run.output
    assert '"kind":"turn_limit"' in tool_results(cast.requests["supervisor"][-1])[-1]


async def test_an_api_error_becomes_a_lost_report_and_can_be_retried(harness) -> None:
    unlucky: list[str] = []

    def flaky(prompt, turn):
        unlucky.append(prompt["task_id"])
        if prompt["task_id"] == unlucky[0]:
            return 400
        return files("security", SECURITY)(prompt, turn)

    cast = Cast(
        [[delegate("security")], [delegate("security")], [say("done")]],
        **good_team(security=flaky),
    )
    run = await harness.run("subagents", cast)
    told = json.dumps(cast.requests["supervisor"][1]["messages"]).replace("\\", "")
    assert '"kind":"api_error"' in told and '"next_step":"retry"' in told
    assert "security(jinja2): lost, api_error" in run.output
    assert "security(jinja2): done" in run.output


async def test_the_budget_covers_the_whole_tree_and_the_desk_survives(harness) -> None:
    cast = Cast(
        [ASK_BOTH, [delegate("usage")], [say("done")]],
        **good_team(usage=lambda prompt, turn: WORKING),
    )
    run = await harness.run("subagents", cast, max_budget_usd=0.003)
    assert "no usable review (error_max_budget_usd)" in run.output
    assert "(severity medium)" in run.output  # the filed security report still counts
    assert run.code == 1
    # The run was closed at the limit. Without that, the subagent would have gone on.
    assert len(cast.requests["usage"]) < 12


# --- the supervisor's own answer ------------------------------------------------------------


async def test_the_final_answer_gets_three_tries(harness: ReviewHarness) -> None:
    cast = Cast([ASK_BOTH, *[[review("upgrade")]] * 9], **good_team())
    run = await harness.run("subagents", cast)
    assert len(cast.requests["supervisor"]) == 1 + 3
    assert "no usable review (error_max_structured_output_retries)" in run.output
    assert run.code == 1


async def test_max_turns_ends_the_whole_run_but_ignores_subagent_turns(harness) -> None:
    def busy(prompt, turn):
        lookup = call("mcp__sources__advisories", package="jinja2", pinned="3.0.3", target="3.1.6")
        return [lookup] if turn < 5 else files("security", SECURITY)(prompt, turn - 5)

    cast = Cast([[delegate("security")]] * 9, **good_team(security=busy))
    run = await harness.run("subagents", cast, max_turns=3)
    assert len(cast.requests["security"]) == 8
    assert len(cast.requests["supervisor"]) == 3
    assert "no usable review (error_max_turns)" in run.output


@pytest.mark.parametrize(
    ("hasty", "reason"),
    [
        (review("upgrade"), "nobody has asked the changes specialist"),
        (review("hold", package="flask"), "decide on each of these exactly once: jinja2"),
        (call("StructuredOutput", decisions=[{"package": "jinja2"}]), "action: Field required"),
    ],
)
async def test_a_review_the_desk_does_not_support_goes_back(harness, hasty, reason) -> None:
    cast = Cast([[delegate("security")], [hasty], [say("done")]], **good_team())
    run = await harness.run("subagents", cast)
    assert reason in tool_results(cast.requests["supervisor"][-1])[-1]
    assert run.code == 1


async def test_severity_is_unknown_not_none_when_security_failed(harness: ReviewHarness) -> None:
    cast = Cast(
        [ASK_BOTH, [review("upgrade", "none")], [review("upgrade", "unknown")]],
        **good_team(
            security=files("security", failed("source_not_found")),
            changes=files("changes", CHANGES | {"breaking": []}),
        ),
    )
    run = await harness.run("subagents", cast)
    assert "severity is 'unknown'" in tool_results(cast.requests["supervisor"][-1])[-1]
    assert run.code == 0 and "upgrade (severity unknown)" in run.output


# --- step 1, for comparison -----------------------------------------------------------------


async def test_plain_text_passes_anything_on(harness: ReviewHarness) -> None:
    def vague(prompt, turn):
        return [say("Mostly fine, I think.")]

    ask = call("Agent", description="x", subagent_type="changes", prompt='{"package": "jinja2"}')
    cast = Cast([[ask], [say("It is safe to upgrade.")]], changes=vague)
    run = await harness.run("plain", cast)
    assert "Mostly fine" in tool_results(cast.requests["supervisor"][1])[0]
    assert run.code == 0 and "jinja2: It is safe to upgrade." in run.output

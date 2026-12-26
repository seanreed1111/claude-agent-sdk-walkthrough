"""Step 3: failing tests send the agent back, and the ways that isn't enough."""

from __future__ import annotations

import dataclasses

import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
)

from tests.fakes import FakeChecks
from tests.integration.conftest import FixHarness
from tests.scripted_api import call, say

pytestmark = pytest.mark.anyio


def needs_jinja_30(text: str) -> bool:
    return "jinja2==3.0.3" in text


async def test_failing_tests_send_the_agent_back_until_they_pass(harness: FixHarness) -> None:
    checks = FakeChecks(passes=needs_jinja_30)
    run = await harness.run(
        [
            [harness.read()],
            [harness.bump("urllib3", "1.26.18", "2.8.1"), harness.bump("jinja2", "3.0.3", "3.1.6")],
            [say("All done!")],  # the Stop hook disagrees
            [call("mcp__checks__last_output")],
            [harness.bump("jinja2", "3.1.6", "3.0.3")],
            [say("jinja2 stays at 3.0.3: the code imports contextfilter.")],
        ],
        checks,
    )
    assert run.code == 0
    assert "jinja2 3.0.3 (latest is 3.1.6)" in run.output
    assert "Fixed, and the tests pass:" in run.output
    assert "urllib3==2.8.1" in run.pyproject and "jinja2==3.0.3" in run.pyproject
    assert len(checks.tested) == 3  # before, after the first try, after the second
    sent_back = str(run.api.requests[3]["messages"][-1])
    assert "retry 1 of 3" in sent_back and "TEST OUTPUT" not in sent_back


async def test_our_limit_ends_an_agent_that_keeps_trying(harness: FixHarness) -> None:
    give_up = [say("I think this is fine.")]
    run = await harness.run(
        [[harness.read()], [harness.bump("jinja2", "3.0.3", "3.1.6")], *[give_up] * 5],
        FakeChecks(passes=needs_jinja_30),
        fix_max_retries=2,
    )
    assert len(run.api.requests) == 5  # read, edit, and three attempts to stop
    assert run.code == 1


async def test_max_turns_ends_the_run_without_asking_the_hook(harness: FixHarness) -> None:
    checks = FakeChecks(passes=needs_jinja_30)
    run = await harness.run(
        [[harness.read()], [harness.bump("jinja2", "3.0.3", "3.1.6")], [say("done")]],
        checks,
        fix_max_turns=2,
    )
    assert run.code == 1 and "error_max_turns" in run.output
    assert len(checks.tested) == 1  # only the check before the run


async def test_the_budget_ends_the_run_without_asking_the_hook(harness: FixHarness) -> None:
    checks = FakeChecks(passes=needs_jinja_30)
    run = await harness.run(
        [[harness.read()], [harness.bump("jinja2", "3.0.3", "3.1.6")], [say("done")]],
        checks,
        max_budget_usd=0.0001,  # less than one scripted response costs
    )
    assert run.code == 1 and "error_max_budget_usd" in run.output
    assert len(checks.tested) == 1  # only the check before the run


async def test_a_structured_answer_ends_the_run_over_the_hooks_objection(
    harness: FixHarness,
) -> None:
    def ask_for_json(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        schema = {"type": "object", "properties": {"done": {"type": "boolean"}}}
        return dataclasses.replace(options, output_format={"type": "json_schema", "schema": schema})

    checks = FakeChecks(passes=needs_jinja_30)
    run = await harness.run(
        [
            [harness.read()],
            [harness.bump("jinja2", "3.0.3", "3.1.6")],
            [call("StructuredOutput", done=True)],
            [say("never asked for")],
        ],
        checks,
        tweak=ask_for_json,
    )
    assert "[result] success" in run.output
    assert len(checks.tested) == 2  # the hook ran, and the tests failed
    assert len(run.api.requests) == 3  # but the agent wasn't sent back


async def test_a_crashing_stop_hook_lets_the_agent_finish(harness: FixHarness) -> None:
    calls = []

    async def crash(
        input_data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        calls.append(input_data["hook_event_name"])
        raise RuntimeError("bug in the hook")

    def break_the_hook(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        broken = [HookMatcher(hooks=[crash], on_failure="block")]
        return dataclasses.replace(options, hooks={**(options.hooks or {}), "Stop": broken})

    run = await harness.run(
        [
            [harness.read()],
            [harness.bump("jinja2", "3.0.3", "3.1.6")],
            [say("done")],
            [say("never asked for")],
        ],
        FakeChecks(passes=needs_jinja_30),
        tweak=break_the_hook,
    )
    assert calls == ["Stop"]
    assert "[result] success" in run.output
    assert len(run.api.requests) == 3  # on_failure="block" didn't send the agent back
    assert run.code == 1 and run.pyproject == harness.original  # the program noticed

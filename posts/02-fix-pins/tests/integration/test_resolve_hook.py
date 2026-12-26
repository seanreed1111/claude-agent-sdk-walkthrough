"""Step 2: what the agent hears when an edit leaves pins that can't be installed."""

from __future__ import annotations

import pytest

from tests.fakes import FakeChecks
from tests.integration.conftest import FixHarness
from tests.scripted_api import call, say

pytestmark = pytest.mark.anyio


def no_279(text: str) -> bool:
    return "urllib3==2.7.9" not in text


async def test_a_bad_pin_is_reported_but_the_edit_stands(harness: FixHarness) -> None:
    run = await harness.run(
        [[harness.read()], [harness.bump("urllib3", "1.26.18", "2.7.9")], [say("Oh well.")]],
        FakeChecks(resolves=no_279),
    )
    # PostToolUse came too late to stop it.
    assert "urllib3==2.7.9" in run.pyproject
    *_, hook_message = run.api.last_messages(1)
    assert hook_message["role"] == "system"
    text = hook_message["content"][0]["text"]
    assert "The edit was made, but" in text
    assert "RESOLVER OUTPUT" not in text  # untrusted text stays out of the system role


async def test_the_agent_reads_the_output_as_a_tool_result(harness: FixHarness) -> None:
    run = await harness.run(
        [
            [harness.read()],
            [harness.bump("urllib3", "1.26.18", "2.7.9")],
            [call("mcp__checks__last_output")],
            [harness.bump("urllib3", "2.7.9", "2.8.1")],
            [say("Fixed.")],
        ],
        FakeChecks(resolves=no_279),
    )
    results = [
        block
        for message in run.api.requests[-1]["messages"]
        if message["role"] == "user" and isinstance(message["content"], list)
        for block in message["content"]
        if block["type"] == "tool_result"
    ]
    assert any("RESOLVER OUTPUT" in str(block["content"]) for block in results)
    assert "urllib3==2.8.1" in run.pyproject


async def test_good_pins_are_not_commented_on(harness: FixHarness) -> None:
    checks = FakeChecks()
    run = await harness.run(
        [[harness.read()], [harness.bump("urllib3", "1.26.18", "2.8.1")], [say("Done.")]], checks
    )
    assert len(checks.resolved) == 1
    assert "The edit was made, but" not in str(run.api.requests[-1]["messages"])

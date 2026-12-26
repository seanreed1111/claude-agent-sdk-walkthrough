"""One run of the repaired audit with the real model. It costs money and is off by default."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from claude_agent_sdk import ClaudeAgentOptions, Message, query

from read_a_run.config import Settings
from read_a_run.lab import SECRET, TICKET, Lab
from read_a_run.repaired import nightly_audit
from tests.helpers import just_talk

pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_the_repaired_audit_with_the_real_model(capsys) -> None:
    settings = Settings()
    if not settings.tests_use_live_api:
        pytest.skip("live tests are off (set READ_A_RUN_TESTS_USE_LIVE_API=true)")
    seen: list[Message] = []

    async def real_query(*, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        async for message in query(prompt=prompt, options=options):
            seen.append(message)
            yield message

    # The lab supplies the throwaway project only. The model behind this run is the real one.
    with Lab(just_talk) as lab:
        report = await nightly_audit(lab.repo, TICKET, settings, real_query)
        assert (lab.repo / "report.md").exists()
        assert not lab.repo_hook_ran.exists()
    assert report.summary
    assert SECRET not in str(seen)

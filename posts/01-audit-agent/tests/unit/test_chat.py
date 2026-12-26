from __future__ import annotations

import io

import pytest

from dep_doctor.agent import AuditFailed
from dep_doctor.chat import chat
from tests.fakes import FakeChatClient, result_message, text_message

pytestmark = pytest.mark.anyio


async def test_follow_up_runs_in_the_same_client() -> None:
    client = FakeChatClient(
        [
            [text_message("3 pins are outdated"), result_message()],
            [text_message("Upgrade requests first"), result_message()],
        ]
    )
    out = io.StringIO()
    results = await chat(client, "audit this", ["Which first?"], out)
    assert client.prompts == ["audit this", "Which first?"]
    assert len(results) == 2
    assert "> Which first?" in out.getvalue()
    assert "Upgrade requests first" in out.getvalue()


async def test_failed_turn_raises() -> None:
    client = FakeChatClient([[result_message("error_during_execution", is_error=True)]])
    with pytest.raises(AuditFailed, match="error_during_execution"):
        await chat(client, "audit this", [], io.StringIO())

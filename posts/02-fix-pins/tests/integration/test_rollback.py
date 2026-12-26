"""Step 4: when the run is over, the file is either proven good or back as it was."""

from __future__ import annotations

import io

import pytest
from claude_agent_sdk import ClaudeSDKClient, UserMessage

from dep_doctor.render import render_message
from tests.fakes import FakeChecks
from tests.integration.conftest import FixHarness
from tests.scripted_api import ScriptedApi, say

pytestmark = pytest.mark.anyio
REWOUND = "[rollback] rewound the agent's edits"


def needs_jinja_30(text: str) -> bool:
    return "jinja2==3.0.3" in text


async def test_an_agent_that_gives_up_is_rolled_back(harness: FixHarness) -> None:
    run = await harness.run(
        [
            [harness.read()],
            [harness.bump("urllib3", "1.26.18", "2.8.1"), harness.bump("jinja2", "3.0.3", "3.1.6")],
            [say("Done.")],
            [say("Still done.")],
        ],
        FakeChecks(passes=needs_jinja_30),
        fix_max_retries=1,
    )
    assert run.code == 1 and run.pyproject == harness.original
    assert REWOUND in run.output and "from the copy in memory" not in run.output
    assert "Rolled back: the project's tests don't pass with the new pins." in run.output


async def test_a_turn_limit_is_rolled_back(harness: FixHarness) -> None:
    run = await harness.run(
        [[harness.read()], [harness.bump("jinja2", "3.0.3", "3.1.6")]],
        FakeChecks(passes=needs_jinja_30),
        fix_max_turns=2,
    )
    assert run.code == 1 and run.pyproject == harness.original
    assert REWOUND in run.output
    assert "Rolled back: the run ended with error_max_turns." in run.output


async def test_a_run_that_passes_is_kept(harness: FixHarness) -> None:
    (harness.project / "uv.lock").touch()
    run = await harness.run(
        [[harness.read()], [harness.bump("urllib3", "1.26.18", "2.8.1")], [say("Done.")]]
    )
    assert run.code == 0 and "[rollback]" not in run.output
    assert "run `uv lock`" in run.output
    assert "urllib3==2.8.1" in run.pyproject


async def test_only_our_own_prompt_is_a_checkpoint(harness: FixHarness) -> None:
    """Why ``fixer.py`` keeps the first user message's id and not the latest."""
    first = await harness.run(
        [[harness.read()], [say("Nothing to do.")]], FakeChecks(), fix_max_retries=1
    )
    ids: list[str] = []
    turns = [
        [harness.bump("jinja2", "3.0.3", "3.1.6")],
        [say("Done.")],
        [say("Still done.")],
    ]
    with ScriptedApi(turns) as api:
        options = first.options
        options.env["ANTHROPIC_BASE_URL"] = api.url
        retries = iter([{"decision": "block", "reason": "Not yet."}, {}])

        async def once(input_data, tool_use_id, context):
            return next(retries)

        assert options.hooks is not None
        options.hooks["Stop"][0].hooks = [once]
        async with ClaudeSDKClient(options) as client:
            await client.query("go")
            async for message in client.receive_response():
                render_message(message, io.StringIO())
                if isinstance(message, UserMessage) and message.tool_use_result is None:
                    assert message.uuid is not None
                    ids.append(message.uuid)
            assert len(ids) == 2  # our prompt, and the Stop hook's feedback
            assert "jinja2==3.1.6" in harness.pyproject.read_text()
            with pytest.raises(Exception, match="No file checkpoint found"):
                await client.rewind_files(ids[1])
            await client.rewind_files(ids[0])
    assert harness.pyproject.read_text() == harness.original

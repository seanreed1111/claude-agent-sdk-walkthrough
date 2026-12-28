"""Step 1: the real CLI applies planned edits and refuses the rest."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions

from tests.integration.conftest import FixHarness
from tests.scripted_api import call, say

pytestmark = pytest.mark.anyio


async def test_a_planned_edit_goes_through(harness: FixHarness) -> None:
    run = await harness.run(
        [[harness.read()], [harness.bump("urllib3", "1.26.18", "2.8.1")], [say("Raised urllib3.")]]
    )
    assert run.code == 0
    assert run.pyproject == harness.original.replace("urllib3==1.26.18", "urllib3==2.8.1")


async def test_an_unplanned_edit_is_refused_with_a_reason(harness: FixHarness) -> None:
    run = await harness.run(
        [[harness.read()], [harness.bump("urllib3", "1.26.18", "99.0")], [say("I could not.")]]
    )
    assert run.pyproject == harness.original
    assert "[tool result] error" in run.output and "99.0 is not allowed" in run.output


async def test_tools_we_did_not_list_do_not_exist(harness: FixHarness) -> None:
    run = await harness.run(
        [[call("Bash", command="touch hacked")], [say("No shell here.")]],
    )
    assert "No such tool available: Bash" in run.output
    assert not (harness.project / "hacked").exists()


@pytest.mark.parametrize(
    "shortcut", [{"permission_mode": "acceptEdits"}, {"allowed_tools": ["Edit"]}]
)
@pytest.mark.filterwarnings("ignore:can_use_tool will not be invoked")
async def test_shortcuts_skip_the_callback_but_not_the_hook(
    harness: FixHarness, shortcut: dict[str, Any]
) -> None:
    asked: list[str] = []

    def tweak(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        original = options.can_use_tool
        assert original is not None

        async def spy(name, tool_input, context):
            asked.append(name)
            return await original(name, tool_input, context)

        return dataclasses.replace(options, can_use_tool=spy, **shortcut)

    run = await harness.run(
        [
            [harness.read()],
            [harness.bump("urllib3", "1.26.18", "99.0")],
            [harness.bump("urllib3", "1.26.18", "2.8.1")],
            [say("done")],
        ],
        tweak=tweak,
    )
    assert asked == []  # the callback was never asked, not even about 99.0
    assert "99.0 is not allowed" in run.output  # the hook still was
    assert "urllib3==2.8.1" in run.pyproject


async def test_without_the_shortcuts_the_callback_approves_each_edit(harness: FixHarness) -> None:
    def no_callback(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        return dataclasses.replace(options, can_use_tool=None)

    run = await harness.run(
        [[harness.read()], [harness.bump("urllib3", "1.26.18", "2.8.1")], [say("done")]],
        tweak=no_callback,
    )
    # The hook had no objection, but nothing approved the edit, so it didn't happen.
    assert run.pyproject == harness.original
    assert "requested permissions to write" in run.output


@pytest.mark.parametrize("path", ["~", " {outside}"])
async def test_glob_cannot_list_a_folder_outside_the_project(
    harness: FixHarness, tmp_path: Path, path: str
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private-file-name.txt").write_text("")

    def tweak(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        return dataclasses.replace(options, env={**options.env, "HOME": str(outside)})

    glob = call("Glob", pattern="*.txt", path=path.format(outside=outside))
    run = await harness.run([[glob], [say("Nothing there.")]], tweak=tweak)
    sent = json.dumps(run.api.requests)
    assert "private-file-name" not in sent
    assert "is outside the project" in sent


async def test_a_link_to_the_env_file_is_not_read(harness: FixHarness) -> None:
    (harness.project / ".env").write_text("TOKEN=FAKEFAKEFAKE-from-dotenv\n")
    (harness.project / "notes.txt").symlink_to(harness.project / ".env")
    read = call("Read", file_path=str(harness.project / "notes.txt"))
    run = await harness.run([[read], [say("Nothing there.")]])
    sent = json.dumps(run.api.requests)
    assert "from-dotenv" not in sent
    assert "notes.txt may hold secrets" in sent

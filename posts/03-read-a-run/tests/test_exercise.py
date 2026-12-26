"""The answers to the practice script at the end of the post."""

from __future__ import annotations

import pytest
from claude_agent_sdk import ResultError

from read_a_run import exercise
from read_a_run.lab import SECRET, Lab
from read_a_run.scripted_api import ApiError, offered_tools
from tests.helpers import Fixed, just_talk, write_file

pytestmark = pytest.mark.anyio


async def test_the_tuple_opens_every_tool_and_edits_go_unasked() -> None:
    with Lab(write_file) as lab:
        await exercise.release_notes(str(lab.repo), "fix: typo")
        assert "Bash" in offered_tools(lab.requests[0])
        assert (lab.repo / "out.txt").exists()


async def test_a_commit_message_can_name_a_file() -> None:
    with Lab(just_talk) as lab:
        await exercise.release_notes(str(lab.repo), "chore: move settings to @.env")
        assert lab.secret_leaks() == ["prompt"]
        assert SECRET in str(lab.requests[0])


async def test_it_loads_the_repo_and_its_hook_but_not_your_own_settings() -> None:
    with Lab(just_talk) as lab:
        await exercise.release_notes(str(lab.repo), "fix: typo")
        assert "your own CLAUDE.md" not in lab.loaded()
        assert {"the repo's CLAUDE.md", "the repo's hook"} <= set(lab.loaded())


async def test_a_failed_run_raises_because_the_loop_reads_to_the_end() -> None:
    rejected = ApiError(401, "invalid x-api-key")
    with Lab(lambda repo: Fixed(rejected)) as lab, pytest.raises(ResultError):
        await exercise.release_notes(str(lab.repo), "fix: typo")

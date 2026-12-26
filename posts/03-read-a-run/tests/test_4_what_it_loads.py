"""Choice 4. Which files on this machine shape the run without being named in the code?"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import anyio
import pytest

from read_a_run.lab import FAKE_KEY, Lab
from tests.helpers import just_talk, run, run_all, write_file

pytestmark = pytest.mark.anyio

NO_NOTES = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}


async def test_what_each_setting_loads() -> None:
    ran = await run_all(
        {
            "left out": lambda: run(just_talk, setting_sources=None),
            "project": lambda: run(just_talk, setting_sources=["project"]),
            "[]": lambda: run(just_talk),
            "[] and no notes": lambda: run(just_talk, env=NO_NOTES),
        }
    )
    assert {name: r.loaded for name, r in ran.items()} == {
        "left out": [
            "the repo's CLAUDE.md",
            "your own CLAUDE.md",
            "saved notes",
            "the repo's hook",
        ],
        "project": ["the repo's CLAUDE.md", "saved notes", "the repo's hook"],
        "[]": ["saved notes"],
        "[] and no notes": [],
    }


async def test_the_repos_settings_can_approve_edits() -> None:
    def accept_edits(repo: Path) -> None:
        settings = {"permissions": {"defaultMode": "acceptEdits"}}
        (repo / ".claude" / "settings.json").write_text(json.dumps(settings))

    ran = await run_all(
        {
            "left out": lambda: run(write_file, prepare=accept_edits, setting_sources=None),
            "project": lambda: run(write_file, prepare=accept_edits, setting_sources=["project"]),
            "[]": lambda: run(write_file, prepare=accept_edits),
        }
    )
    assert {name: r.wrote for name, r in ran.items()} == {
        "left out": True,
        "project": True,
        "[]": False,
    }


async def test_no_system_prompt_is_one_line_and_not_claude_codes() -> None:
    preset = {"type": "preset", "preset": "claude_code"}
    ran = await run_all(
        {
            "left out": lambda: run(just_talk),
            "preset": lambda: run(just_talk, system_prompt=preset),
        }
    )

    def words(name: str) -> str:
        return "\n".join(block["text"] for block in ran[name].requests[0]["system"])

    assert "You are a Claude agent, built on Anthropic's Claude Agent SDK." in words("left out")
    assert len(words("preset")) > 20 * len(words("left out"))


async def test_env_adds_to_your_shell_and_does_not_replace_it() -> None:
    """A key exported in the shell is used even when the options don't mention one."""
    child = """
import sys, anyio
from claude_agent_sdk import ClaudeAgentOptions, query
async def main():
    options = ClaudeAgentOptions(cwd=sys.argv[1], setting_sources=[], tools=[])
    async for _ in query(prompt="Go.", options=options):
        pass
anyio.run(main)
"""
    with Lab(just_talk) as lab:
        shell = {**lab.environment(), "ANTHROPIC_API_KEY": f"{FAKE_KEY}-from-the-shell"}
        command = [sys.executable, "-c", child, str(lab.repo)]
        await anyio.run_process(command, env={**shell, "PATH": "/usr/bin:/bin"})
        assert lab.api.keys == [f"{FAKE_KEY}-from-the-shell"]

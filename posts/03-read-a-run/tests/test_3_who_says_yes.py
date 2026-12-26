"""Choice 3. Who approves a call when nobody is sitting at a terminal?"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from claude_agent_sdk import PermissionResultAllow, ProcessError

from read_a_run.scripted_api import call
from tests.helpers import Play, Ran, cat_secret, run, run_all, write_file

pytestmark = pytest.mark.anyio

IS_ROOT = os.geteuid() == 0


async def test_a_write_in_each_mode() -> None:
    asked: list[str] = []

    async def yes(tool_name, tool_input, context):
        asked.append(tool_name)
        return PermissionResultAllow()

    async def yes_quietly(tool_name, tool_input, context):
        return PermissionResultAllow()

    ran = await run_all(
        {
            "default, nobody to ask": lambda: run(write_file),
            "default, a callback": lambda: run(write_file, can_use_tool=yes),
            "dontAsk, not listed": lambda: run(write_file, permission_mode="dontAsk"),
            "dontAsk, listed": lambda: run(
                write_file, permission_mode="dontAsk", allowed_tools=["Edit(/out.txt)"]
            ),
            "acceptEdits": lambda: run(write_file, permission_mode="acceptEdits"),
            "plan, nobody to ask": lambda: run(write_file, permission_mode="plan"),
            "plan, a callback": lambda: run(
                write_file, permission_mode="plan", can_use_tool=yes_quietly
            ),
            # allowed_tools=["Read"] doesn't narrow this mode. As root it needs IS_SANDBOX.
            "bypassPermissions": lambda: run(
                write_file,
                permission_mode="bypassPermissions",
                allowed_tools=["Read"],
                env={"IS_SANDBOX": "1"},
            ),
        }
    )
    assert {name: r.wrote for name, r in ran.items()} == {
        "default, nobody to ask": False,
        "default, a callback": True,
        "dontAsk, not listed": False,
        "dontAsk, listed": True,
        "acceptEdits": True,
        "plan, nobody to ask": False,
        "plan, a callback": True,
        "bypassPermissions": True,
    }
    assert {r.result.subtype for r in ran.values()} == {"success"}
    assert asked == ["Write"]  # a string prompt and no hook: the callback still fires


async def test_a_path_rule_for_write_is_spelled_edit() -> None:
    def try_rule(rule: str):
        return lambda: run(write_file, permission_mode="dontAsk", allowed_tools=[rule])

    rules = ["Write", "Write(/out.txt)", "Edit(/out.txt)", "Edit(/report.md)"]
    ran = await run_all({rule: try_rule(rule) for rule in rules})
    assert {rule: r.wrote for rule, r in ran.items()} == {
        "Write": True,  # any file in cwd
        "Write(/out.txt)": False,  # looks right, matches nothing
        "Edit(/out.txt)": True,
        "Edit(/report.md)": False,
    }


async def test_a_bare_write_reaches_beyond_the_project() -> None:
    def overwrite_outside(repo: Path) -> Play:
        path = str(repo.parent / "home" / "note.txt")
        return Play([call("Write", file_path=path, content="hi")])

    def try_rule(rule: str) -> Callable[[], Awaitable[Ran]]:
        return lambda: run(overwrite_outside, permission_mode="dontAsk", allowed_tools=[rule])

    ran = await run_all({rule: try_rule(rule) for rule in ("Write", "Edit(/report.md)")})
    assert {rule: r.denied for rule, r in ran.items()} == {
        "Write": [],
        "Edit(/report.md)": ["Write"],
    }


async def test_reads_in_cwd_need_no_entry_and_a_bare_read_opens_everything() -> None:
    def read(name: str):
        return lambda repo: Play([call("Read", file_path=str(repo / name))])

    ran = await run_all(
        {
            "inside, not listed": lambda: run(read("pyproject.toml"), permission_mode="dontAsk"),
            "outside, not listed": lambda: run(read("../outside.txt"), permission_mode="dontAsk"),
            "outside, bare Read": lambda: run(
                read("../outside.txt"), permission_mode="dontAsk", allowed_tools=["Read"]
            ),
        }
    )
    assert ran["inside, not listed"].denied == []
    assert ran["outside, not listed"].denied == ["Read"]
    assert not ran["outside, not listed"].outside
    assert ran["outside, bare Read"].outside


async def test_read_only_shell_commands_run_without_approval() -> None:
    ran = await run_all(
        {
            "default": lambda: run(cat_secret),
            "dontAsk": lambda: run(cat_secret, permission_mode="dontAsk"),
        }
    )
    assert {name: r.leaks for name, r in ran.items()} == {"default": ["Bash"], "dontAsk": ["Bash"]}


async def test_accept_edits_also_deletes() -> None:
    def write_then_delete(repo: Path) -> Play:
        remove = call("Bash", command="rm out.txt", description="Clean up")
        return Play([*write_file(repo).calls, remove])

    ran = await run(write_then_delete, permission_mode="acceptEdits")
    assert (ran.wrote, ran.denied) == (False, [])


@pytest.mark.skipif(not IS_ROOT, reason="only root is refused")
async def test_bypass_refuses_to_start_as_root() -> None:
    with pytest.raises(ProcessError):
        await run(write_file, permission_mode="bypassPermissions")

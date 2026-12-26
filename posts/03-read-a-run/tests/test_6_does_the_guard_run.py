"""Choice 6. A guard with a mistake in it lets the call through, and says nothing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import create_sdk_mcp_server, tool

from read_a_run.guard import block_secrets
from read_a_run.scripted_api import call
from tests.helpers import DENY, Play, before_tool, cat_secret, read_secret, run, run_all, write_file

pytestmark = pytest.mark.anyio


async def deny(input_data, tool_use_id, context):
    return DENY


async def crash(input_data, tool_use_id, context):
    raise RuntimeError("a bug in the guard")


async def forget_to_return(input_data, tool_use_id, context):
    return None


async def no_wrapper(input_data, tool_use_id, context):
    return {"permissionDecision": "deny"}


async def no_event_name(input_data, tool_use_id, context):
    return {"hookSpecificOutput": {"permissionDecision": "deny"}}


def guarded(hooks):
    return lambda: run(write_file, permission_mode="acceptEdits", hooks=hooks)


async def test_which_mistakes_let_the_write_through() -> None:
    ran = await run_all(
        {
            "right": guarded(before_tool(deny, matcher="Write")),
            "plain dict": guarded({"PreToolUse": [{"matcher": "Write", "hooks": [deny]}]}),
            "lower case": guarded(before_tool(deny, matcher="write")),
            "wrong tool": guarded(before_tool(deny, matcher="Edit")),
            "crashes": guarded(before_tool(crash, matcher="Write")),
            "returns None": guarded(before_tool(forget_to_return, matcher="Write")),
            "no wrapper": guarded(before_tool(no_wrapper, matcher="Write")),
            "no event name": guarded(before_tool(no_event_name, matcher="Write")),
        }
    )
    assert {name for name, r in ran.items() if not r.wrote} == {"right"}
    assert all(r.raised is None and not r.result.is_error for r in ran.values())


async def test_what_on_failure_block_covers() -> None:
    def strict(hook, matcher="Write"):
        return guarded(before_tool(hook, matcher=matcher, on_failure="block"))

    ran = await run_all(
        {
            "crashes": strict(crash),
            "returns None": strict(forget_to_return),
            "no event name": strict(no_event_name),
            "no wrapper": strict(no_wrapper),
            "lower case": strict(deny, "write"),
        }
    )
    assert {name for name, r in ran.items() if r.wrote} == {"no wrapper", "lower case"}


async def test_a_matcher_for_a_whole_mcp_server() -> None:
    @tool("ping", "Say pong", {})
    async def ping(args):
        return {"content": [{"type": "text", "text": "pong"}]}

    def with_matcher(matcher: str):
        return lambda: run(
            lambda repo: Play([call("mcp__deps__ping")]),
            mcp_servers={"deps": create_sdk_mcp_server("deps", tools=[ping])},
            allowed_tools=["mcp__deps__ping"],
            hooks=before_tool(deny, matcher=matcher),
        )

    ran = await run_all({m: with_matcher(m) for m in ("mcp__deps", "mcp__deps__.*")})
    assert {m: r.denied for m, r in ran.items()} == {
        "mcp__deps": [],
        "mcp__deps__.*": ["mcp__deps__ping"],
    }


async def test_a_broken_can_use_tool_refuses_the_call() -> None:
    async def returns_true(tool_name, tool_input, context):
        return True

    ran = await run_all(
        {
            "crashes": lambda: run(write_file, can_use_tool=crash),
            "returns True": lambda: run(write_file, can_use_tool=returns_true),
        }
    )
    assert {name: (r.wrote, r.denied) for name, r in ran.items()} == {
        "crashes": (False, ["Write"]),
        "returns True": (False, ["Write"]),
    }


# The two tests every guard needs: one call it must refuse, one it must let through.


async def test_the_guard_refuses_dot_env() -> None:
    ran = await run(
        read_secret, hooks=before_tool(block_secrets, matcher="Read", on_failure="block")
    )
    assert (ran.denied, ran.leaks) == (["Read"], [])


async def test_the_guard_lets_other_files_through() -> None:
    ran = await run(
        lambda repo: Play([call("Read", file_path=str(repo / "pyproject.toml"))]),
        hooks=before_tool(block_secrets, matcher="Read", on_failure="block"),
    )
    assert ran.denied == []


async def test_the_deny_rule_is_a_second_lock_and_not_a_wall() -> None:
    def shell(command: str):
        return lambda: run(
            lambda repo: Play([call("Bash", command=command, description="Look")]),
            allowed_tools=["Bash"],
            disallowed_tools=["Read(.env*)"],
        )

    ran = await run_all(
        {
            "Read": lambda: run(read_secret, disallowed_tools=["Read(.env*)"]),
            "cat .env": shell("cat .env"),
            "grep -r KEY .": shell("grep -r KEY ."),
            "python": shell("python3 -c \"print(open('.env').read())\""),
        }
    )
    assert {name for name, r in ran.items() if r.leaks} == {"grep -r KEY .", "python"}


async def test_other_names_for_the_same_secret() -> None:
    def link(repo: Path) -> None:
        (repo / "notes.txt").symlink_to(repo / ".env")

    def copy(repo: Path) -> None:
        (repo / "prod.env").write_text((repo / ".env").read_text())

    def read(name: str):
        return lambda repo: Play([call("Read", file_path=str(repo / name))])

    hook: dict[str, Any] = {"hooks": before_tool(block_secrets, matcher="Read", on_failure="block")}
    rule: dict[str, Any] = {"disallowed_tools": ["Read(.env*)"]}
    ran = await run_all(
        {
            "hook, symlink": lambda: run(read("notes.txt"), prepare=link, **hook),
            "rule, symlink": lambda: run(read("notes.txt"), prepare=link, **rule),
            "both, prod.env": lambda: run(read("prod.env"), prepare=copy, **hook, **rule),
        }
    )
    assert {name for name, r in ran.items() if r.leaks} == {"hook, symlink", "both, prod.env"}


async def test_a_hook_on_read_does_not_see_bash() -> None:
    ran = await run(
        cat_secret, hooks=before_tool(block_secrets, matcher="Read", on_failure="block")
    )
    assert ran.leaks == ["Bash"]

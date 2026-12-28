from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
from claude_agent_sdk import (
    HookContext,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

from dep_doctor.permissions import make_can_use_tool, make_secret_file_hook, path_policy


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    (root / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    (root / ".env").write_text("TOKEN=FAKEFAKEFAKE\n")
    (tmp_path / "outside.txt").write_text("not yours\n")
    (root / "escape").symlink_to(tmp_path / "outside.txt")
    (root / "notes.txt").symlink_to(root / ".env")
    (root / "manifest").symlink_to(root / "pyproject.toml")
    return root


@pytest.mark.parametrize(
    ("tool", "tool_input", "allowed"),
    [
        ("Read", {"file_path": "pyproject.toml"}, True),
        ("Read", {"file_path": "src"}, True),
        ("Read", {"file_path": ".env"}, False),
        ("Read", {"file_path": ".env.local"}, False),
        ("Read", {"file_path": "prod.env"}, False),
        ("Read", {"file_path": "../outside.txt"}, False),
        ("Read", {"file_path": "escape"}, False),  # symlink pointing out
        ("Read", {"file_path": "notes.txt"}, False),  # symlink to .env
        ("Read", {"file_path": "manifest"}, True),  # symlink to pyproject.toml
        ("Read", {"file_path": "/etc/passwd"}, False),
        ("Read", {}, False),
        ("Glob", {"pattern": "**/pyproject.toml"}, True),
        ("Glob", {"pattern": "*.toml", "path": "src"}, True),
        ("Glob", {"pattern": "../*"}, False),
        ("Glob", {"pattern": "/etc/*"}, False),
        ("Glob", {"pattern": "*", "path": "/"}, False),
        ("Glob", {"pattern": "*", "path": "~"}, False),  # the CLI makes this the home folder
        ("Glob", {"pattern": "*", "path": "~/src"}, False),
        ("Glob", {"pattern": "*", "path": " /etc"}, False),  # the CLI trims the space
        ("Glob", {"pattern": "*", "path": "\ufeff/etc"}, False),
        ("Read", {"file_path": "~/.ssh/config"}, False),
        ("ToolSearch", {"query": "pypi"}, True),
        ("StructuredOutput", {"project": "x"}, True),
        ("Bash", {"command": "cat .env"}, False),
        ("Write", {"file_path": "x.py", "content": ""}, False),
    ],
)
def test_path_policy(project: Path, tool: str, tool_input: dict[str, Any], allowed: bool) -> None:
    assert (path_policy(project, tool, tool_input) is None) is allowed


def test_absolute_path_inside_project_is_fine(project: Path) -> None:
    assert path_policy(project, "Read", {"file_path": str(project / "pyproject.toml")}) is None


@pytest.mark.anyio
async def test_hook_denies_env_read(project: Path) -> None:
    matcher = make_secret_file_hook(project)
    hook = matcher.hooks[0]
    output = await hook(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Read",
            "tool_input": {"file_path": ".env"},
            "tool_use_id": "t1",
            "session_id": "s-1",
            "transcript_path": "/tmp/t.jsonl",
            "cwd": str(project),
        },
        "t1",
        HookContext(signal=None),
    )
    decision = cast(dict[str, Any], output)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert ".env" in decision["permissionDecisionReason"]


@pytest.mark.anyio
async def test_hook_has_no_opinion_on_safe_reads(project: Path) -> None:
    hook = make_secret_file_hook(project).hooks[0]
    output = await hook(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Read",
            "tool_input": {"file_path": "pyproject.toml"},
            "tool_use_id": "t1",
            "session_id": "s-1",
            "transcript_path": "/tmp/t.jsonl",
            "cwd": str(project),
        },
        "t1",
        HookContext(signal=None),
    )
    assert output == {}


@pytest.mark.anyio
async def test_can_use_tool_allows_and_denies(project: Path) -> None:
    can_use_tool = make_can_use_tool(project)
    context = ToolPermissionContext(tool_use_id="t1")
    assert isinstance(
        await can_use_tool("Read", {"file_path": "pyproject.toml"}, context), PermissionResultAllow
    )
    denied = await can_use_tool("Read", {"file_path": "../outside.txt"}, context)
    assert isinstance(denied, PermissionResultDeny)
    assert "outside the project" in denied.message

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from dep_doctor.permissions import make_guard, tool_problem
from dep_doctor.tools import PYPI_TOOL

pytestmark = pytest.mark.anyio


@pytest.fixture
def project(tmp_path: Path) -> Path:
    project = tmp_path / "alice" / "shop"
    project.mkdir(parents=True)
    (project / "pyproject.toml").touch()
    (project / ".env").touch()
    (project / "notes.txt").symlink_to(".env")
    (tmp_path / "bob").mkdir()
    (project / "bob").symlink_to(tmp_path / "bob")
    return project


def test_what_it_may_do(project: Path) -> None:
    fine: list[tuple[str, dict[str, Any]]] = [
        ("Read", {"file_path": "pyproject.toml"}),
        ("Read", {"file_path": str(project / "src" / "a.py")}),
        ("Glob", {"pattern": "**/*.toml"}),
        ("Glob", {"pattern": "*", "path": "src"}),
        (PYPI_TOOL, {"name": "requests"}),
        ("ToolSearch", {"query": "pypi"}),
    ]
    assert [tool_problem(project, tool, given) for tool, given in fine] == [None] * len(fine)


@pytest.mark.parametrize(
    ("tool", "given"),
    [
        ("Bash", {"command": "ls"}),
        ("Write", {"file_path": "x"}),
        ("Read", {}),
        *(
            ("Read", {"file_path": path})
            for path in (
                "../../bob/x",
                "/etc/passwd",
                "/proc/self/environ",
                "bob/x",
                ".env",
                "notes.txt",
                "~/.ssh/id_rsa",
                " /etc/passwd",
                "/etc/passwd\n",
                "a\0b",
            )
        ),
        *(
            ("Glob", {"pattern": "*", "path": path})
            for path in ("~", " /etc", "\ufeff/etc", "/etc", "..", "bob")
        ),
        *(("Glob", {"pattern": pattern}) for pattern in ("/etc/*", " ~/*", "a/../../*", " /etc/*")),
    ],
)
def test_what_it_may_not(project: Path, tool: str, given: dict[str, Any]) -> None:
    assert tool_problem(project, tool, given)


async def test_the_guard_blocks_when_it_breaks(project: Path) -> None:
    guard = make_guard(project)
    assert guard.on_failure == "block"
    assert guard.matcher is None  # every tool

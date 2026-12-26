from __future__ import annotations

from pathlib import Path

import pytest

from dep_doctor.permissions import tool_problem

FILES = ("Read", "Glob")


@pytest.mark.parametrize(
    ("tool", "tool_input"),
    [
        ("Read", {"file_path": "app.py"}),
        ("Glob", {"pattern": "**/*.py"}),
        ("Glob", {"pattern": "*.py", "path": "src"}),
    ],
)
def test_reading_the_project_is_fine(tmp_path: Path, tool: str, tool_input: dict[str, str]) -> None:
    assert tool_problem(tmp_path, FILES, tool, tool_input) is None


@pytest.mark.parametrize(
    ("tool", "tool_input", "reason"),
    [
        ("Read", {"file_path": ".env"}, "secrets"),
        ("Read", {"file_path": "link.txt"}, "secrets"),
        ("Read", {"file_path": "/etc/passwd"}, "outside"),
        ("Read", {"file_path": "../x.py"}, "outside"),
        ("Glob", {"pattern": "../*"}, "outside"),
        ("Glob", {"pattern": "/etc/*"}, "outside"),
        ("Glob", {"pattern": "*", "path": "/etc"}, "outside"),
        ("Bash", {"command": "ls"}, "not one of your tools"),
        ("Agent", {}, "not one of your tools"),
    ],
)
def test_everything_else_is_not(
    tmp_path: Path, tool: str, tool_input: dict[str, str], reason: str
) -> None:
    (tmp_path / ".env").write_text("X=FAKEFAKEFAKE")
    (tmp_path / "link.txt").symlink_to(tmp_path / ".env")
    assert reason in (tool_problem(tmp_path, FILES, tool, tool_input) or "")


def test_a_tool_that_is_not_yours(tmp_path: Path) -> None:
    assert tool_problem(tmp_path, ("Agent",), "Read", {"file_path": "app.py"})

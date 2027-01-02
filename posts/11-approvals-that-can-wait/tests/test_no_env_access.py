"""Fails if any code reads or writes environment variables directly.

All configuration goes through approvals_that_wait.config.Settings, built once at startup.
Ruff's banned-api rule (TID251) catches `os.environ` and friends; this test also
catches aliases such as `from os import environ` and pytest's monkeypatch.setenv.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
FORBIDDEN = {"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv", "setenv", "delenv"}
FILES = sorted([*(ROOT / "src").rglob("*.py"), *(ROOT / "tests").rglob("*.py")])


def _violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        name = None
        if isinstance(node, ast.Attribute):
            name = node.attr
        elif isinstance(node, ast.Name):
            name = node.id
        elif isinstance(node, ast.alias):
            name = node.name
        if name in FORBIDDEN:
            found.append(f"{path.name}:{getattr(node, 'lineno', '?')} uses {name}")
    return found


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_direct_environment_access(path: Path) -> None:
    assert _violations(path) == []


def test_the_check_catches_violations(tmp_path: Path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_text("import os\nfrom os import getenv\nkey = os.environ['X']\n")
    assert _violations(bad) == ["bad.py:2 uses getenv", "bad.py:3 uses environ"]

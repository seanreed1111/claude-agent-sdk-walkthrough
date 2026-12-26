from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from dep_doctor.fix_policy import fix_policy
from dep_doctor.plan import Upgrade, UpgradePlan

TEXT = """\
# requests==2.31.0 has advisories
[project]
name = "x"
dependencies = [
    "requests[socks]==2.31.0",
    "jinja2==3.0.3",
    "click==8.1.0",
    "idna>=3",
]

[tool.uv]
package = false
"""
PLAN = UpgradePlan(
    upgrades=[
        Upgrade(name="requests", pinned="2.31.0", ceiling="2.34.2", severity="low", advisories=[]),
        Upgrade(name="jinja2", pinned="3.0.3", ceiling="3.1.6", severity="low", advisories=[]),
    ],
    skipped=[],
)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    (root / "pyproject.toml").write_text(TEXT)
    (root / "app.py").write_text("x = 1\n")
    return root


def edit(old: str, new: str, path: str = "pyproject.toml", **extra: Any) -> dict[str, Any]:
    return {"file_path": path, "old_string": old, "new_string": new, **extra}


@pytest.mark.parametrize(
    "tool_input",
    [
        edit('"requests[socks]==2.31.0"', '"requests[socks]==2.34.2"'),
        edit("jinja2==3.0.3", "jinja2==3.1.0"),
        edit("==3.0.3", "==3.1.6"),
        edit(
            '"requests[socks]==2.31.0",\n    "jinja2==3.0.3"',
            '"requests[socks]==2.32.4",\n    "jinja2==3.1.6"',
        ),
    ],
)
def test_planned_version_changes_are_allowed(project: Path, tool_input: dict[str, Any]) -> None:
    assert fix_policy(project, PLAN, "Edit", tool_input) is None


@pytest.mark.parametrize(
    ("tool_input", "reason"),
    [
        (edit("x = 1", "x = 2", path="app.py"), "only the project's own pyproject.toml"),
        (edit("a", "b", path="../pyproject.toml"), "only the project's own pyproject.toml"),
        (edit("a", "b", path="/etc/passwd"), "only the project's own pyproject.toml"),
        (edit("", "x"), "exactly"),
        (edit("flask==1.0", "flask==2.0"), "exactly"),
        (edit("2.31.0", "2.34.2"), "more than once"),
        (edit("jinja2==3.0.3", "jinja2==9.9.9"), "9.9.9 is not allowed"),
        (edit("jinja2==3.0.3", "jinja2==2.11.2"), "2.11.2 is not allowed"),
        (edit("click==8.1.0", "click==8.2.0"), "click is not in the upgrade plan"),
        (edit("jinja2==3.0.3", "jinja3==3.1.6"), "only the version number"),
        (edit("[socks]==2.31.0", "[socks,evil]==2.34.2"), "only the version number"),
        (edit("jinja2==3.0.3", "jinja2>=3.0.3"), "only the version number"),
        (edit("jinja2==3.0.3", "jinja2 @ https://evil.example/j.whl"), "only the version number"),
        (edit("idna>=3", "idna>=2"), "nothing else"),
        (edit('    "click==8.1.0",\n', ""), "added or removed"),
        (edit('"idna>=3",', '"idna>=3",\n    "evil==1.0",'), "added or removed"),
        (edit("package = false", "package = true"), "nothing else"),
        (edit("# requests==2.31.0 has advisories", "# all good"), "nothing else"),
        (edit('"jinja2==3.0.3",', '"jinja2==3.1.6", # x'), "nothing else"),
        (edit("[project]", "[project"), "break pyproject.toml"),
    ],
)
def test_everything_else_is_denied(project: Path, tool_input: dict[str, Any], reason: str) -> None:
    assert reason in (fix_policy(project, PLAN, "Edit", tool_input) or "")


@pytest.mark.parametrize(
    ("tool", "tool_input", "allowed"),
    [
        ("Read", {"file_path": "app.py"}, True),
        ("Read", {"file_path": ".env"}, False),
        ("Glob", {"pattern": "**/*.py"}, True),
        ("Write", {"file_path": "pyproject.toml", "content": ""}, False),
        ("Bash", {"command": "sed -i s/a/b/ pyproject.toml"}, False),
    ],
)
def test_other_tools_keep_the_audit_rules(
    project: Path, tool: str, tool_input: dict[str, Any], allowed: bool
) -> None:
    assert (fix_policy(project, PLAN, tool, tool_input) is None) is allowed


def test_an_entry_quoted_twice_is_never_edited(project: Path) -> None:
    file = project / "pyproject.toml"
    file.write_text(TEXT + '# "jinja2==3.0.3" is held back\n')
    both = edit("jinja2==3.0.3", "jinja2==3.1.6", replace_all=True)
    for tool_input in (edit('    "jinja2==3.0.3"', '    "jinja2==3.1.6"'), both):
        assert "more than one place" in (fix_policy(project, PLAN, "Edit", tool_input) or "")

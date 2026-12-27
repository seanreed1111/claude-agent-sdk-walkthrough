from __future__ import annotations

import pytest

from dep_doctor.brief import brief_problem, change_problem, unmet_goals
from dep_doctor.contracts import Brief, Goal
from tests.harness import EXAMPLE

PINS = (EXAMPLE / "pyproject.toml").read_text()
GOALS = (Goal(package="Jinja2", version="3.1.6"),)


def brief(may_edit_code: bool | None = None) -> Brief:
    return Brief(goals=GOALS, may_edit_code=may_edit_code)


def problem(after: str) -> str | None:
    return change_problem(brief(), "pyproject.toml", PINS, after)


def test_the_requested_pin_may_change_and_change_back() -> None:
    assert problem(PINS.replace("jinja2==3.0.3", "jinja2==3.1.6")) is None
    assert problem(PINS) is None


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("jinja2==3.0.3", "jinja2==3.1.5", "asks for jinja2 3.1.6, and nothing else"),
        ("jinja2==3.0.3", "jinja2>=3.1.6", "asks for jinja2 3.1.6, and nothing else"),
        ("urllib3==1.26.18", "urllib3==2.8.1", "doesn't mention urllib3"),
        ('    "urllib3==1.26.18",\n', "", "doesn't add or remove"),
        ('requires-python = ">=3.12"', 'requires-python = ">=3.13"', "only the pins"),
        ('dev = ["pytest==9.2.0"]', "dev = []", "only the pins"),
        ('testpaths = ["tests"]', "testpaths = []", "only the pins"),
        ("[project]", "[project", "break pyproject.toml"),
        ("# A small", "# LOL, a small", "only the pins"),
        ("package = false", "package = 0", "only the pins"),
    ],
)
def test_anything_else_is_a_problem(old: str, new: str, reason: str) -> None:
    after = PINS.replace(old, new)
    assert after != PINS
    assert reason in (problem(after) or "")


def test_code_needs_a_decision() -> None:
    def code(decision: bool | None, path: str = "order_emails.py") -> str | None:
        return change_problem(brief(decision), path, "a", "b")

    assert code(True) is None
    assert "nobody has decided" in (code(None) or "")
    assert "stays as it is" in (code(False) or "")
    for path in ("tests/a.py", "test/a.py", "test_it.py", "it_test.py", "conftest.py"):
        assert "the tests decide" in (code(True, path) or "")
    assert "doesn't cover README.md" in (code(True, "README.md") or "")


def test_unmet_goals() -> None:
    assert unmet_goals(brief(), PINS) == ["Jinja2 isn't at 3.1.6 yet"]
    assert unmet_goals(brief(), PINS.replace("3.0.3", "3.1.6")) == []
    assert unmet_goals(brief(), "[project]\ndependencies = []") == ["Jinja2 isn't at 3.1.6 yet"]
    assert unmet_goals(brief(), "[") == ["pyproject.toml can't be read any more"]


def test_a_marker_after_the_version_stays_as_it_is() -> None:
    def pinned(version: str) -> str:
        return f"[project]\ndependencies = [\"jinja2=={version}; python_version < '3.12'\"]"

    assert change_problem(brief(), "pyproject.toml", pinned("3.1"), pinned("3.1.6")) is None
    broken = pinned("3.1.6").replace("3.12", "3.1.62")
    assert change_problem(brief(), "pyproject.toml", pinned("3.1"), broken)


@pytest.mark.parametrize(
    ("goals", "reason"),
    [
        ([("jinjaa2", "3.1.6")], "not an exact == pin"),
        ([("pytest", "9.2.1")], "not an exact == pin"),  # in a group, not in the dependencies
        ([("jinja2", "3.1.6"), ("Jinja2", "3.1.5")], "named twice"),
        ([("jinja2", "3.1.6x")], "not a version"),
    ],
)
def test_a_goal_that_can_never_be_met(goals: list[tuple[str, str]], reason: str) -> None:
    request = Brief(goals=tuple(Goal(package=p, version=v) for p, v in goals))
    assert reason in (brief_problem(request, PINS) or "")


def test_a_package_pinned_twice_needs_a_person() -> None:
    twice = PINS.replace('dev = ["', 'dev = ["jinja2==3.0.3", "')
    assert "more than one place" in (brief_problem(brief(), twice) or "")
    assert brief_problem(brief(), PINS) is None

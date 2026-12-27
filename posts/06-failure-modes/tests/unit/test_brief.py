from __future__ import annotations

import pytest

from dep_doctor.brief import change_problem, unmet_goals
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
    for path in ("tests/test_order_emails.py", "test_it.py", "tests/conftest.py"):
        assert "the tests decide" in (code(True, path) or "")
    assert "doesn't cover README.md" in (code(True, "README.md") or "")


def test_unmet_goals() -> None:
    assert unmet_goals(brief(), PINS) == ["Jinja2 is 3.0.3, and the brief asks for 3.1.6"]
    assert unmet_goals(brief(), PINS.replace("3.0.3", "3.1.6")) == []
    assert unmet_goals(brief(), "[project]\ndependencies = []") == [
        "Jinja2 is missing, and the brief asks for 3.1.6"
    ]
    assert unmet_goals(brief(), "[") == ["pyproject.toml can't be read any more"]

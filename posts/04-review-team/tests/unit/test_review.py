from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from dep_doctor.contracts import (
    Action,
    Assignment,
    ChangesReport,
    Lost,
    Review,
    Role,
    SecurityReport,
    Upgrade,
    UsageReport,
)
from dep_doctor.desk import Desk
from dep_doctor.review import boldest_action, decide, known_severity, print_review, review_problem
from tests.scripts import CHANGES, SECURITY, USAGE

LOST = Lost(kind="turn_limit", detail="It ran out of turns.")
NOTHING_BREAKS = ChangesReport.model_validate(CHANGES | {"breaking": []})
BREAKS = ChangesReport.model_validate(CHANGES)
USED = UsageReport.model_validate(USAGE)
UNUSED = UsageReport.model_validate(USAGE | {"uses": []})
SAFE = SecurityReport.model_validate(SECURITY | {"severity": "none", "advisories": []})


def make_desk(**outcomes: Any) -> Desk:
    desk = Desk(Path("."), [Upgrade(package="jinja2", pinned="3.0.3", target="3.1.6")])
    for role in ("security", "changes", "usage"):
        if role in outcomes:
            _file(desk, role, outcomes[role])
    return desk


def _file(desk: Desk, role: Role, outcome: Any) -> None:
    desk.assign(role, role, Assignment(package="jinja2"))
    desk.file(role, outcome)


@pytest.mark.parametrize(
    ("outcomes", "action"),
    [
        ({"changes": NOTHING_BREAKS}, "upgrade"),
        ({"changes": BREAKS, "usage": UNUSED}, "upgrade"),
        ({"changes": BREAKS, "usage": USED}, "change_code_first"),
        ({"changes": BREAKS, "usage": LOST}, "hold"),
        ({"changes": BREAKS}, "hold"),
        ({"changes": LOST}, "hold"),
        ({}, "hold"),
    ],
)
def test_the_boldest_action_the_reports_support(outcomes: dict[str, Any], action: Action) -> None:
    desk = make_desk(**outcomes)
    assert boldest_action(desk, "jinja2") == action
    assert decide(desk).decisions[0].action == action


def test_no_security_report_is_not_good_news() -> None:
    assert known_severity(make_desk(security=SAFE), "jinja2") == "none"
    assert known_severity(make_desk(security=LOST), "jinja2") == "unknown"
    assert known_severity(make_desk(), "jinja2") == "unknown"


def _review(action: Action, severity: str = "unknown") -> Review:
    decision = {"package": "Jinja2", "action": action, "severity": severity, "because": "x"}
    return Review.model_validate({"decisions": [decision]})


def test_a_supervisor_may_be_more_careful_but_not_bolder() -> None:
    desk = make_desk(security=LOST, changes=BREAKS, usage=USED)
    assert review_problem(_review("hold"), desk) is None
    assert review_problem(_review("change_code_first"), desk) is None
    assert "don't support 'upgrade'" in (review_problem(_review("upgrade"), desk) or "")
    assert "severity is 'unknown'" in (review_problem(_review("hold", "none"), desk) or "")


def test_every_package_exactly_once() -> None:
    desk = make_desk(security=SAFE, changes=NOTHING_BREAKS)
    twice = Review(decisions=[*_review("hold").decisions] * 2)
    for wrong in (Review(decisions=[]), twice):
        assert "exactly once" in (review_problem(wrong, desk) or "")


def test_the_printed_review_shows_what_the_program_has_on_file() -> None:
    lines: list[str] = []
    desk = make_desk(security=LOST, changes=BREAKS, usage=USED)
    print_review(decide(desk), desk, lines.append)
    text = "\n".join(lines)
    assert "order_emails.py:8: from jinja2 import Environment, contextfilter" in text
    assert "security: turn_limit: It ran out of turns." in text


def test_the_programs_own_review_passes_its_own_check() -> None:
    for usage in (USED, UNUSED, LOST):
        desk = make_desk(security=SAFE, changes=BREAKS, usage=usage)
        assert review_problem(decide(desk), desk) is None

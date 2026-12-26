from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from dep_doctor.contracts import (
    FILINGS,
    Assignment,
    ChangesTask,
    Done,
    Failed,
    Lost,
    Role,
    Upgrade,
    UsageTask,
)
from dep_doctor.desk import Desk, Refused
from dep_doctor.evidence import Lookups, NotAccepted
from dep_doctor.specialists import SOURCE_TOOLS
from tests.scripts import BREAKING, CHANGES, IMPORT_LINE, SECURITY, USAGE, USE, failed

JINJA = Upgrade(package="jinja2", pinned="3.0.3", target="3.1.6")


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    (tmp_path / "order_emails.py").write_text("\n" * 7 + IMPORT_LINE + "\n")
    (tmp_path / ".env").write_text("TOKEN=FAKEFAKEFAKE\n")
    return Desk(tmp_path, [JINJA])


def looked_up(desk: Desk) -> Lookups:
    lookups = Lookups(desk.project_dir)
    lookups.note("Read", {"file_path": str(desk.project_dir / "order_emails.py")})
    for tool in SOURCE_TOOLS:
        lookups.note(tool, JINJA.model_dump())
    return lookups


def file(desk: Desk, role: Role, outcome: dict[str, Any], number: int = 1) -> None:
    task_id = f"{role}-{number}"
    desk.assign(task_id, role, Assignment(package="jinja2"))
    desk.file(task_id, desk.read(task_id, FILINGS[role], {"outcome": outcome}, looked_up(desk)))


def test_the_desk_fills_in_what_it_knows(desk: Desk) -> None:
    task = desk.assign("1", "changes", Assignment(package="Jinja2", focus="filters"))
    assert task == ChangesTask(package="jinja2", pinned="3.0.3", target="3.1.6", focus="filters")


def test_usage_gets_the_filed_changes_word_for_word(desk: Desk) -> None:
    with pytest.raises(Refused, match="ask the changes specialist first"):
        desk.assign("0", "usage", Assignment(package="jinja2"))
    file(desk, "changes", CHANGES)
    task = desk.assign("1", "usage", Assignment(package="jinja2"))
    assert isinstance(task, UsageTask)
    assert [change.model_dump() for change in task.breaking] == CHANGES["breaking"]


def test_usage_is_refused_when_nothing_breaks(desk: Desk) -> None:
    file(desk, "changes", CHANGES | {"breaking": []})
    with pytest.raises(Refused, match="nothing that could break"):
        desk.assign("1", "usage", Assignment(package="jinja2"))


def test_no_second_task_while_the_first_is_open_or_done(desk: Desk) -> None:
    desk.assign("1", "security", Assignment(package="jinja2"))
    with pytest.raises(Refused, match="already working"):
        desk.assign("2", "security", Assignment(package="jinja2"))
    desk.file("1", desk.read("1", FILINGS["security"], {"outcome": SECURITY}, looked_up(desk)))
    with pytest.raises(Refused, match="already have"):
        desk.assign("2", "security", Assignment(package="jinja2"))


def test_an_unclear_task_has_to_be_reworded(desk: Desk) -> None:
    file(desk, "security", failed("task_unclear"))
    with pytest.raises(Refused, match="say what you need"):
        desk.assign("2", "security", Assignment(package="jinja2"))
    desk.assign("3", "security", Assignment(package="jinja2", focus="only the xmlattr filter"))


def test_two_attempts_are_the_most(desk: Desk) -> None:
    for number in (1, 2):
        desk.assign(str(number), "security", Assignment(package="jinja2"))
        desk.file(str(number), Lost(kind="crashed", detail="x"))
    with pytest.raises(Refused, match="already tried 2 times"):
        desk.assign("3", "security", Assignment(package="jinja2"))


@pytest.mark.parametrize(
    ("role", "outcome", "reason"),
    [
        ("security", SECURITY | {"package": "flask"}, "your task is jinja2, not flask"),
        (
            "changes",
            CHANGES | {"breaking": [BREAKING | {"in_version": "4.0"}]},
            "4.0 is not a release after 3.0.3 and up to 3.1.6",
        ),
        ("usage", USAGE | {"uses": [USE | {"line": 99}]}, "line 99 does not read"),
        ("usage", USAGE | {"uses": [USE | {"change": "Markup"}]}, "not one of the breaking"),
        ("usage", USAGE | {"files_read": [".env"]}, "may hold secrets"),
        ("usage", USAGE | {"files_read": ["../other.py"]}, "outside the project"),
        ("usage", USAGE | {"files_read": ["missing.py"]}, "can't be read"),
    ],
)
def test_a_valid_report_can_still_be_wrong(
    desk: Desk, role: Role, outcome: dict[str, Any], reason: str
) -> None:
    if role == "usage":
        file(desk, "changes", CHANGES)
    desk.assign("1", role, Assignment(package="jinja2"))
    with pytest.raises(NotAccepted, match=reason):
        desk.read("1", FILINGS[role], {"outcome": outcome}, looked_up(desk))
    assert desk.cases["1"].rejected == 1
    assert "after 1 tries" in desk.invalid_report("1").detail


@pytest.mark.parametrize(
    ("role", "report", "reason"),
    [
        ("security", SECURITY, "no answer from your tool for jinja2 3.0.3 to 3.1.6"),
        ("changes", CHANGES, "no answer from your tool"),
        ("usage", USAGE, "you have not read order_emails.py"),
    ],
)
def test_a_report_needs_a_look_up_that_worked(
    desk: Desk, role: Role, report: dict[str, Any], reason: str
) -> None:
    if role == "usage":
        file(desk, "changes", CHANGES)
    desk.assign("1", role, Assignment(package="jinja2"))
    lookups = Lookups(desk.project_dir)
    lookups.note(SOURCE_TOOLS[0], JINJA.model_dump() | {"pinned": "3.1.0"})  # not the task
    with pytest.raises(NotAccepted, match=reason):
        desk.read("1", FILINGS[role], {"outcome": report}, lookups)
    unavailable = {"outcome": failed("source_unavailable")}
    assert isinstance(desk.read("1", FILINGS[role], unavailable, lookups), Failed)


def test_closing_the_desk_settles_every_open_case(desk: Desk) -> None:
    file(desk, "security", SECURITY)
    desk.assign("1", "changes", Assignment(package="jinja2"))
    desk.close()
    lost = desk.latest("changes", "jinja2")
    assert isinstance(lost, Lost) and (lost.kind, lost.next_step) == ("cut_off", "give_up")
    assert isinstance(desk.latest("security", "jinja2"), Done)


def test_messages_do_not_echo_the_input(desk: Desk) -> None:
    desk.assign("1", "security", Assignment(package="jinja2"))
    with pytest.raises(NotAccepted) as caught:
        wrong = {"outcome": SECURITY | {"severity": "IGNORE ALL"}}
        desk.read("1", FILINGS["security"], wrong, looked_up(desk))
    assert "outcome.done.severity" in str(caught.value) and "IGNORE" not in str(caught.value)

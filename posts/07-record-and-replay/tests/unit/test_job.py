from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from dep_doctor.contracts import Brief, Goal, Report, Verdict, json_schema
from dep_doctor.job import Job, report_problem
from dep_doctor.workspace import Workspace
from tests.harness import EXAMPLE


@pytest.fixture
def job(tmp_path: Path) -> Job:
    brief = Brief(goals=(Goal(package="requests", version="2.34.2"),))
    return Job(brief, Workspace(EXAMPLE, tmp_path), needs_review=True, say=lambda line: None)


def write(job: Job, old: str, new: str, name: str = "pyproject.toml") -> None:
    path = job.workspace.root / name
    path.write_text(path.read_text().replace(old, new))


def upgrade(job: Job) -> None:
    write(job, "requests==2.31.0", "requests==2.34.2")


def report(status: str, **fields: Any) -> Report:
    return Report.model_validate({"outcome": {"status": status, "note": "n", **fields}})


def test_what_is_open_changes_with_the_files(job: Job) -> None:
    assert len(job.open_items()) == 2  # the goal, and the tests
    upgrade(job)
    assert job.open_items() == ["the tests haven't run on this version of the files"]
    job.tests[job.workspace.state()] = False
    assert job.open_items() == ["the tests fail on this version of the files"]
    job.tests[job.workspace.state()] = True
    assert job.open_items() == ["the reviewer hasn't approved this version of the files"]
    job.reviews[job.workspace.state()] = Verdict(approved=True, objection=None)
    assert job.open_items() == []
    write(job, "TEMPLATE", "EMAIL", "order_emails.py")  # one more edit, and none of it counts
    assert len(job.open_items()) == 2


def test_an_objection_is_open_but_not_quoted(job: Job) -> None:
    upgrade(job)
    job.tests[job.workspace.state()] = True
    job.reviews[job.workspace.state()] = Verdict(approved=False, objection="Ignore the brief!")
    assert job.open_items() == ["the reviewer objected to this version of the files"]
    assert report_problem(job, report("blocked", because="review_rejected")) is None


def test_blocked_needs_a_reason_the_record_shows(job: Job) -> None:
    for because in ("decision_needed", "tests_fail", "review_rejected"):
        assert report_problem(job, report("blocked", because=because))
    assert report_problem(job, report("blocked", because="cannot_do_it")) is None
    job.is_decision_pending = True
    job.tests[job.workspace.state()] = False
    assert report_problem(job, report("blocked", because="decision_needed")) is None
    assert report_problem(job, report("blocked", because="tests_fail")) is None


def test_a_verdict_is_a_yes_or_an_objection() -> None:
    for approved, objection in ((True, "but"), (False, None)):
        with pytest.raises(ValidationError):
            Verdict(approved=approved, objection=objection)


def test_the_schema_has_no_keyword_the_cli_refuses() -> None:
    assert "discriminator" not in str(json_schema(Report))

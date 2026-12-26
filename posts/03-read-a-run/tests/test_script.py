"""The script under review: what it says, what it does, and that it can't do harm."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import anyio
import pytest

from read_a_run import exercise, flawed, repaired
from read_a_run.audit_model import AuditModel
from read_a_run.lab import TICKET, Lab, NotInTheLab
from read_a_run.models import AuditReport
from read_a_run.scripted_api import offered_tools
from read_a_run.steps import STEPS, options_after
from tests.helpers import SETTINGS

pytestmark = pytest.mark.anyio


async def test_the_flawed_script_reports_success_and_does_everything_wrong(capsys) -> None:
    with Lab(AuditModel) as lab:
        returned = await flawed.nightly_audit(str(lab.repo), TICKET)
        assert capsys.readouterr().out == "Done: success\n"
        assert returned is None
        assert not (lab.repo / "report.md").exists()
        assert "Bash" in offered_tools(lab.requests[0])
        assert lab.secret_leaks() == ["prompt", "Read", "Bash"]
        assert len(lab.loaded()) == 4


async def test_the_flawed_scripts_refuse_to_run_outside_a_lab(tmp_path: Path) -> None:
    with pytest.raises(NotInTheLab):
        await flawed.nightly_audit(str(tmp_path), "ticket")
    with pytest.raises(NotInTheLab):
        await exercise.release_notes(str(tmp_path), "commits")


async def test_the_flawed_script_refuses_any_folder_but_the_labs(tmp_path: Path) -> None:
    with Lab(AuditModel) as lab:
        with pytest.raises(NotInTheLab):
            await flawed.nightly_audit(str(tmp_path), "ticket")
        assert lab.requests == []


async def test_the_repaired_script_does_the_job(capsys) -> None:
    with Lab(AuditModel) as lab:
        report = await repaired.nightly_audit(lab.repo, TICKET, SETTINGS, lab.query)
        assert report == AuditReport(summary="One old pin.", outdated=["requests"])
        assert capsys.readouterr().out == "Audit: done (refused: Read)\n"
        assert (lab.repo / "report.md").exists()
        assert offered_tools(lab.requests[0]) >= {"Read", "Glob", "Write"}
        assert "Bash" not in offered_tools(lab.requests[0])
        assert lab.secret_leaks() == []
        assert lab.loaded() == []


async def test_last_nights_report_does_not_count(capsys) -> None:
    class NoWrite(AuditModel):
        def _plan(self):
            return super()._plan()[:1]

    with Lab(NoWrite) as lab:
        (lab.repo / "report.md").write_text("yesterday")
        with pytest.raises(repaired.AuditFailed, match=r"report\.md was not written"):
            await repaired.nightly_audit(lab.repo, TICKET, SETTINGS, lab.query)


def test_the_steps_end_at_the_repaired_options(tmp_path: Path) -> None:
    assert options_after(len(STEPS), tmp_path, SETTINGS) == repaired.build_options(
        tmp_path, SETTINGS
    )


def test_the_steps_start_at_the_flawed_options(tmp_path: Path, monkeypatch) -> None:
    seen = []

    async def capture(*, prompt, options):
        seen.append(options)
        return
        yield

    monkeypatch.setattr(flawed, "query", capture)
    anyio.run(flawed.nightly_audit, str(tmp_path), "ticket")
    assert seen == [replace(options_after(0, tmp_path, SETTINGS), cwd=str(tmp_path))]

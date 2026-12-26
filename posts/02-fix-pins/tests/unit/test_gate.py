from __future__ import annotations

from pathlib import Path

import pytest

from dep_doctor.checks import CheckLog, CheckResult
from dep_doctor.gate import Gate
from tests.fakes import FakeChecks

pytestmark = pytest.mark.anyio


async def test_each_version_of_the_file_is_tested_once(tmp_path: Path) -> None:
    file = tmp_path / "pyproject.toml"
    checks, log = FakeChecks(passes=lambda text: text == "good"), CheckLog()
    gate = Gate(tmp_path, checks, log)
    for text, ok in [("good", True), ("bad", False), ("bad", False), ("good", True)]:
        file.write_text(text)
        assert (await gate.check()).ok is ok
    assert checks.tested == ["good", "bad"] and gate.runs == 2
    assert log.output == "3 passed"  # always the result for the file as it is now


async def test_a_check_that_crashes_counts_as_failing(tmp_path: Path) -> None:
    class Broken(FakeChecks):
        async def run_tests(self, project_dir: Path) -> CheckResult:
            raise OSError("no uv")

    (tmp_path / "pyproject.toml").write_text("x")
    result = await Gate(tmp_path, Broken(), CheckLog()).check()
    assert result == CheckResult(False, "the tests could not be run: no uv")


async def test_a_missing_file_counts_as_failing(tmp_path: Path) -> None:
    gate = Gate(tmp_path, FakeChecks(), CheckLog())
    assert not (await gate.check()).ok


async def test_a_file_that_changes_during_the_run_is_not_approved(tmp_path: Path) -> None:
    file = tmp_path / "pyproject.toml"

    class Meddled(FakeChecks):
        async def run_tests(self, project_dir: Path) -> CheckResult:
            result = await super().run_tests(project_dir)
            file.write_text("saved by someone else")
            return result

    file.write_text("x")
    gate = Gate(tmp_path, Meddled(), CheckLog())
    result = await gate.check()
    assert not result.ok and "changed while the tests ran" in result.output
    assert gate.runs == 0  # and the answer isn't remembered

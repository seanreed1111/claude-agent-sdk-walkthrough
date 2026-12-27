"""One line per problem, for loud failures and for silent ones."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from dep_doctor.cli import make_recorder
from dep_doctor.fix import check_runs_dir
from runlog.store import RUN_ID, delete_old
from tests import scripts
from tests.fakes import ScriptedModels, make_settings
from tests.harness import FixHarness
from tests.recordings import codes, record
from tests.scripted_api import Block
from tests.show import FAILURES

pytestmark = pytest.mark.anyio


async def test_a_silent_failure_writes_a_line_that_says_what_to_do(harness: FixHarness) -> None:
    settings = make_settings(runs_dir=harness.runs)
    said: list[str] = []
    recorder = make_recorder(settings, harness.folder / "project", said.append)
    failure = FAILURES["stale-tests"]
    run = await harness.run(
        ScriptedModels(failure.agent),
        without=failure.also_off,
        extra_args=[*failure.args(), "--observe"],
        recorder=recorder,
    )
    assert run.result is not None and run.result.subtype == "success"  # the SDK is content
    (text,) = (harness.runs / "errors.jsonl").read_text().splitlines()
    line = json.loads(text)
    assert line["code"] == "STALE_CHECK" and line["category"] == "agent"
    assert line["is_retryable"] is False and "fingerprint" in line["hint"]
    assert line["replay"] == f"dep-doctor runs replay {recorder.run_id[:8]}"
    assert line["session_id"] == run.result.session_id and line["steps"]
    assert any("STALE_CHECK" in text for text in said)


@pytest.mark.parametrize(
    ("status", "code"), [(529, "API_BUSY"), (429, "API_BUSY"), (400, "API_REFUSED")]
)
async def test_an_api_error_says_if_trying_again_could_help(
    harness: FixHarness, status: int, code: str
) -> None:
    class Broken(ScriptedModels):
        def __call__(self, body: dict[str, object]) -> list[Block] | int:  # type: ignore[override]
            return status

    run = await harness.run(Broken([]), without=["review"], is_recorded=True)
    assert run.log is not None and run.code == 1
    assert codes(run.log.events()) == {code}


async def test_observing_changes_nothing(harness: FixHarness) -> None:
    run, _ = await record(harness, "extra-change")
    assert run.code == 0 and run.is_untouched
    assert "Only observed" in run.output


def test_records_stay_out_of_the_project(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="outside the project"):
        check_runs_dir(tmp_path / "runs", tmp_path)
    check_runs_dir(tmp_path / "runs", tmp_path / "project")


async def test_old_records_are_deleted_and_nothing_else_is(harness: FixHarness) -> None:
    _, log = await record(harness, "stale-tests")
    other = harness.runs / "my-notes"
    other.mkdir()
    (other / "events.jsonl").write_text("mine\n")
    assert delete_old(harness.runs, 14) == []
    old = time.time() - 15 * 86_400
    for folder in (log.folder, other):
        os.utime(folder / "events.jsonl", (old, old))
    assert RUN_ID.fullmatch(log.folder.name)
    assert delete_old(harness.runs, 14) == [log.folder.name]
    assert other.exists() and not log.folder.exists()


async def test_a_loop_is_reported_while_it_runs(harness: FixHarness) -> None:
    settings = make_settings(runs_dir=harness.runs)
    lines: list[int] = []
    models = ScriptedModels(scripts.RUNS_THE_SAME_TESTS_FOREVER)
    recorder = make_recorder(
        settings,
        harness.folder / "project",
        lambda text: lines.append(len(models.requests["agent"])) if "!!" in text else None,
    )
    await harness.run(
        models,
        without=["review"],
        extra_args=["--may-edit-code", "yes", "--observe"],
        recorder=recorder,
    )
    assert lines[0] <= 6 and len(models.requests["agent"]) == 30

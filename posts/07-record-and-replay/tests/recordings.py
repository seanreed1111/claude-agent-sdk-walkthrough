"""The ten failures of post 6, recorded while the guards only watch."""

from __future__ import annotations

import io
from typing import Any

from dep_doctor.again import Again, play
from runlog.events import AnyEvent, Finding
from runlog.store import FolderRunLog
from tests import scripts
from tests.fakes import FakeChecks, FakePerson, ScriptedModels, make_settings
from tests.harness import FixHarness, FixRun
from tests.levels import Level
from tests.show import FAILURES

# Each failure, the code of its finding, and how much the record has to know to show it.
EXPECTED = {
    "extra-change": ("UNASKED_CHANGE", Level.REQUEST),
    "skipped-work": ("FALSE_CLAIM", Level.REQUEST),
    "stale-tests": ("STALE_CHECK", Level.RESULTS),
    "same-step": ("REPEATED_CALL", Level.CALLS),
    "back-and-forth": ("REPEATED_CALL", Level.CALLS),
    "early-stop": ("NO_REPORT", Level.CALLS),
    "polishing": ("WORK_AFTER_DONE", Level.REQUEST),
    "assumption": ("DECISION_ASSUMED", Level.REQUEST),
    "ignored-objection": ("OBJECTION_IGNORED", Level.RESULTS),
    "rubber-stamp": ("BLIND_REVIEW", Level.CALLS),
}


async def record(harness: FixHarness, name: str) -> tuple[FixRun, FolderRunLog]:
    failure = FAILURES[name]
    run = await harness.run(
        ScriptedModels(failure.agent, failure.reviewer),
        goals=failure.goals,
        without=failure.also_off,
        extra_args=[*failure.args(), "--observe"],
        is_recorded=True,
    )
    assert run.log is not None
    return run, run.log


async def record_good_run(harness: FixHarness) -> tuple[FixRun, FolderRunLog]:
    models = ScriptedModels(scripts.GOOD_AGENT, scripts.GOOD_REVIEWER)
    run = await harness.run(models, person=FakePerson(True), is_recorded=True)
    assert run.log is not None and run.code == 0
    return run, run.log


async def replay(harness: FixHarness, log: FolderRunLog, folder: str, **kwargs: Any) -> Again:
    settings = make_settings(runs_dir=harness.runs, **kwargs.pop("settings", {}))
    return await play(log, settings, harness.folder / folder, io.StringIO(), **kwargs)


def codes(events: list[AnyEvent]) -> set[str]:
    return {event.code for event in events if isinstance(event, Finding)}


__all__ = ["EXPECTED", "FakeChecks", "codes", "record", "record_good_run", "replay"]

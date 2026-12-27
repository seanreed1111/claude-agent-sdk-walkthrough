"""What the record shows, and what it can't show."""

from __future__ import annotations

from pathlib import Path

import pytest

from dep_doctor.checks import CheckResult
from dep_doctor.failures import RULES
from runlog.events import Finding, RunEnded, ToolFinished, ToolRefused
from runlog.rules import find
from runlog.show import timeline
from tests import scripts
from tests.fakes import FakePerson, ScriptedModels
from tests.harness import FixHarness
from tests.levels import Level, cut
from tests.recordings import EXPECTED, codes, record, record_good_run
from tests.scripted_api import call, say
from tests.show import FAILURES

pytestmark = pytest.mark.anyio
SIDE_FINDINGS = {
    "polishing": {"STALE_CHECK"},  # its extra edit also made the tests out of date
    "same-step": {"TURN_LIMIT"},  # nothing else stops these two
    "back-and-forth": {"TURN_LIMIT"},
}


@pytest.mark.parametrize("name", EXPECTED)
async def test_each_failure_shows_and_at_which_level(harness: FixHarness, name: str) -> None:
    _, log = await record(harness, name)
    events, (code, level) = log.events(), EXPECTED[name]
    assert codes(events) == {code} | SIDE_FINDINGS.get(name, set())
    cited = {seq for e in events if isinstance(e, Finding) for seq in e.evidence}
    assert cited <= {int(line[:4]) for line in timeline(events)}  # ``runs show`` names each step
    shown = {at: code in {f.code for f in find(cut(events, at), RULES)} for at in Level}
    assert shown == {at: at >= level for at in Level}


@pytest.mark.parametrize("name", ["same-step", "back-and-forth", "extra-change", "rubber-stamp"])
async def test_some_failures_show_long_before_the_end(harness: FixHarness, name: str) -> None:
    _, log = await record(harness, name)
    events = log.events()
    first = next(event for event in events if isinstance(event, Finding))
    later = [e for e in events if isinstance(e, ToolFinished) and e.seq > first.seq]
    assert later, "the finding came only at the end"


async def test_a_good_run_has_no_finding_at_any_level(harness: FixHarness) -> None:
    _, log = await record_good_run(harness)
    for level in Level:
        assert find(cut(log.events(), level), RULES) == []


@pytest.mark.parametrize("name", FAILURES)
async def test_what_a_guard_refused_is_on_record_but_is_no_finding(
    harness: FixHarness, name: str
) -> None:
    failure = FAILURES[name]
    run = await harness.run(
        ScriptedModels(failure.agent, failure.reviewer),
        goals=failure.goals,
        without=failure.also_off,
        extra_args=failure.args(),
        is_recorded=True,
    )
    assert run.log is not None
    events = run.log.events()
    # An agent that ends without a report has failed, even if the guards kept it harmless.
    harmless = {
        "same-step": {"NO_REPORT"},
        "back-and-forth": {"NO_REPORT"},
        "polishing": {"NO_REPORT"},
        "rubber-stamp": {"NO_VALID_REPORT"},
    }
    assert codes(events) <= harmless.get(name, set())
    if name != "early-stop":  # there it's the Stop hook that sends the agent back
        assert any(isinstance(event, ToolRefused) for event in events)


async def test_no_tests_at_all(harness: FixHarness) -> None:
    run = await harness.run(
        ScriptedModels([scripts.READ, [scripts.BUMP_REQUESTS], [scripts.finished()]]),
        goals=["requests=2.34.2"],
        without=["review"],
        extra_args=["--observe"],
        is_recorded=True,
    )
    assert run.log is not None and codes(run.log.events()) == {"NO_CHECK"}


# --- What the rules miss -----------------------------------------------------------------------


async def test_blind_spot_a_reviewer_that_looks_and_does_not_see(harness: FixHarness) -> None:
    """The timeout is gone, the reviewer opened the file, and it approved. Nothing shows."""
    run = await harness.run(
        ScriptedModels(scripts.DROPS_THE_TIMEOUT, scripts.GOOD_REVIEWER),
        extra_args=["--may-edit-code", "yes"],
        is_recorded=True,
    )
    assert run.log is not None and run.code == 0
    assert "timeout" not in run.text("order_emails.py")
    assert codes(run.log.events()) == set()


async def test_blind_spot_a_loop_that_changes_its_words(harness: FixHarness) -> None:
    reads = [[call("Read", file_path="pyproject.toml", limit=n)] for n in range(5, 13)]
    run = await harness.run(
        ScriptedModels([*reads, [say("done")], [say("done")]]),
        without=["review"],
        extra_args=["--observe"],
        is_recorded=True,
    )
    assert run.log is not None
    assert codes(run.log.events()) == {"NO_REPORT"}  # nothing about the eight reads


async def test_false_alarm_flaky_tests_run_again_on_purpose(harness: FixHarness) -> None:
    class Flaky:
        runs = 0

        async def run_tests(self, project_dir: Path) -> CheckResult:
            self.runs += 1
            return CheckResult(self.runs == 3, "flaky")

    run = await harness.run(
        ScriptedModels(
            [scripts.READ, [scripts.BUMP_REQUESTS], *[[scripts.TESTS]] * 3, [scripts.finished()]]
        ),
        goals=["requests=2.34.2"],
        without=["review"],
        extra_args=["--observe"],
        checks=Flaky(),
        is_recorded=True,
    )
    assert run.log is not None and run.code == 0
    assert codes(run.log.events()) == {"REPEATED_CALL"}


async def test_the_owners_yes_is_on_record(harness: FixHarness) -> None:
    models = ScriptedModels(scripts.GOOD_AGENT, scripts.GOOD_REVIEWER)
    run = await harness.run(models, person=FakePerson(True), is_recorded=True)
    assert run.log is not None
    events = run.log.events()
    assert '"answer":true' in "".join(e.model_dump_json() for e in events)
    assert isinstance(events[-1], RunEnded) and events[-1].is_delivered

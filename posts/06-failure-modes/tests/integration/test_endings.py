"""Runs that end some other way: the record decides, not how the run ended."""

from __future__ import annotations

import pytest

from dep_doctor.job import Job
from tests import scripts
from tests.fakes import FakePerson, ScriptedModels
from tests.harness import FixHarness
from tests.scripted_api import say

pytestmark = pytest.mark.anyio
YES = ("--may-edit-code", "yes")


async def test_finished_work_counts_even_when_the_run_hits_a_limit(harness: FixHarness) -> None:
    models = ScriptedModels(scripts.GOOD_AGENT, scripts.GOOD_REVIEWER)
    run = await harness.run(models, person=FakePerson(True), max_turns=7)  # one short
    assert "no report (error_max_turns)" in run.output
    assert run.code == 0 and "jinja2==3.1.6" in run.text()


async def test_unfinished_work_never_counts(harness: FixHarness) -> None:
    run = await harness.run(ScriptedModels(scripts.GOOD_AGENT), max_turns=2)
    assert run.code == 1 and run.is_untouched


async def test_a_silent_reviewer_is_not_an_approval(harness: FixHarness) -> None:
    models = ScriptedModels(scripts.GOOD_AGENT, [[say("Looks great to me!")]])
    run = await harness.run(models, extra_args=YES)
    assert run.code == 1 and "the reviewer hasn't approved" in run.output
    assert "The reviewer gave no verdict." in models.seen("agent")
    assert "Looks great to me" not in models.seen("agent")


async def test_reviews_run_out(harness: FixHarness) -> None:
    agent = [
        scripts.READ,
        [scripts.BUMP_REQUESTS, scripts.BUMP_JINJA, scripts.FIX_CODE],
        [scripts.TESTS],
        [scripts.REVIEW],
        [scripts.DROP_TIMEOUT],
        [scripts.TESTS],
        [scripts.REVIEW],
        [scripts.blocked("review_rejected", "The reviewer still objects.")],
    ]
    reviewer = [scripts.READ, [scripts.object_to("no")], [say("filed")]]
    run = await harness.run(ScriptedModels(agent, reviewer), extra_args=YES, max_tries=1)
    assert "No more reviews" in run.output and "refused report" not in run.output
    assert "The agent's note: The reviewer still objects." in run.output
    assert run.code == 1 and run.is_untouched


async def test_a_broken_guard_lets_nothing_through(
    harness: FixHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: Job) -> list[str]:
        raise RuntimeError("bug in a guard")

    calls = 0
    real = Job.open_items

    def broken_in_hooks(self: Job) -> list[str]:
        nonlocal calls
        calls += 1
        return real(self) if self.is_decision_pending else broken(self)

    monkeypatch.setattr(Job, "open_items", broken_in_hooks)
    with pytest.raises(RuntimeError):  # the program's own check fails loudly too
        await harness.run(ScriptedModels(scripts.GOOD_AGENT), extra_args=YES)
    assert calls > 1
    project = next(harness.folder.rglob("run-1/order-emails/pyproject.toml"))
    work = next(harness.folder.rglob("work/order-emails/pyproject.toml"))
    assert "requests==2.31.0" in project.read_text() and "requests==2.31.0" in work.read_text()


async def test_files_outside_the_workspace_are_out_of_reach(harness: FixHarness) -> None:
    models = ScriptedModels(
        [
            [
                scripts.read("/etc/hostname"),
                scripts.read("../../claude-config/x"),
                scripts.read(".env"),
            ],
            [scripts.blocked("cannot_do_it")],
        ]
    )
    run = await harness.run(models)
    assert run.output.count("refused Read: that is not one of this project's files") == 3


async def test_the_agent_can_hold_finished_work_back(harness: FixHarness) -> None:
    held = [*scripts.GOOD_AGENT[:-1], [scripts.blocked("cannot_do_it", "Something looks off.")]]
    run = await harness.run(ScriptedModels(held, scripts.GOOD_REVIEWER), extra_args=YES)
    assert run.code == 1 and run.is_untouched and "Something looks off." in run.output


async def test_an_impossible_request_costs_nothing(harness: FixHarness) -> None:
    models = ScriptedModels(scripts.GOOD_AGENT)
    with pytest.raises(SystemExit, match="reqeusts is not an exact == pin"):
        await harness.run(models, goals=["reqeusts=2.34.2"])
    assert not models.requests["agent"]


async def test_two_reviews_in_one_turn_are_one_too_many(harness: FixHarness) -> None:
    agent = [*scripts.DROPS_THE_TIMEOUT[:4], [scripts.REVIEW, scripts.REVIEW], [scripts.finished()]]
    run = await harness.run(ScriptedModels(agent, scripts.CAREFUL_REVIEWER), extra_args=YES)
    assert "refused Agent: One review at a time." in run.output
    assert run.output.count("reviewer objected: ") == 1
    assert run.code == 1 and run.is_untouched

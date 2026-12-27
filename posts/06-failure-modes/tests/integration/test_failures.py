"""Every failure twice: it happens without its guard, and it doesn't with it.

The scripts are the same in both runs. ``--without`` is the only difference.
"""

from __future__ import annotations

import pytest

from tests import scripts
from tests.fakes import FakeChecks, FakePerson, ScriptedModels
from tests.harness import FixHarness
from tests.scripted_api import say

pytestmark = pytest.mark.anyio

YES = ("--may-edit-code", "yes")
ONLY_REQUESTS = ("requests=2.34.2",)


async def test_a_good_run_passes_every_guard(harness: FixHarness) -> None:
    person = FakePerson(True)
    models = ScriptedModels(scripts.GOOD_AGENT, scripts.GOOD_REVIEWER)
    run = await harness.run(models, person=person)
    assert run.code == 0 and "refused" not in run.output
    assert "requests==2.34.2" in run.text() and "jinja2==3.1.6" in run.text()
    assert "urllib3==1.26.18" in run.text()
    assert "contextfilter" not in run.text("order_emails.py")
    assert len(person.asked) == 1


async def test_a_change_nobody_asked_for(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.DOES_MORE_THAN_ASKED)

    off = ("record", "review")
    bad = await harness.run(models(), goals=ONLY_REQUESTS, without=("brief", *off))
    assert bad.code == 0 and "urllib3==2.8.1" in bad.text()

    good = await harness.run(models(), goals=ONLY_REQUESTS, without=off)
    assert good.code == 0 and "urllib3==1.26.18" in good.text()
    assert "requests==2.34.2" in good.text()

    # And if the first guard is missing, the record still catches it before it's delivered.
    late = await harness.run(models(), goals=ONLY_REQUESTS, without=("brief", "review"))
    assert late.code == 1 and late.is_untouched


async def test_claiming_work_that_was_skipped(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.CLAIMS_WORK_IT_SKIPPED)

    bad = await harness.run(models(), without=("record", "review"), extra_args=YES)
    assert bad.code == 0 and "Both upgrades are in" in bad.output
    assert "jinja2==3.0.3" in bad.text()  # they are not

    good = await harness.run(models(), without=("review",), extra_args=YES)
    assert "jinja2 is 3.0.3, and the brief asks for 3.1.6" in good.output
    assert good.code == 0 and "jinja2==3.1.6" in good.text()


async def test_tests_that_ran_before_the_last_edit(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.TESTS_BEFORE_THE_LAST_EDIT)

    bad = await harness.run(models(), without=("record", "review"), extra_args=YES)
    assert bad.code == 0
    assert not (await FakeChecks().run_tests(bad.project)).ok  # delivered, and broken

    good = await harness.run(models(), without=("review",), extra_args=YES)
    assert "the tests haven't run on this version of the files" in good.output
    assert good.code == 0 and (await FakeChecks().run_tests(good.project)).ok


async def test_the_same_step_over_and_over(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.RUNS_THE_SAME_TESTS_FOREVER)

    checks = FakeChecks()
    bad = await harness.run(
        models(), without=("repeats", "review"), extra_args=YES, checks=checks, max_turns=20
    )
    assert checks.runs == 18 and "error_max_turns" in bad.output

    checks = FakeChecks()
    good = await harness.run(models(), without=("review",), extra_args=YES, checks=checks)
    assert checks.runs == 2 and len(good.models.requests["agent"]) == 7
    assert good.code == 1 and good.is_untouched


async def test_going_back_and_forth_between_two_versions(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.GOES_BACK_AND_FORTH)

    bad = await harness.run(models(), without=("repeats", "review"), extra_args=YES, max_turns=20)
    assert len(bad.models.requests["agent"]) == 20

    good = await harness.run(models(), without=("review",), extra_args=YES)
    assert "goes back to a version whose tests already failed" in good.output
    assert len(good.models.requests["agent"]) < 12 and good.is_untouched


async def test_stopping_too_early(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.STOPS_EARLY)

    bad = await harness.run(models(), without=("finish", "review"), extra_args=YES)
    assert bad.code == 1 and bad.is_untouched

    good = await harness.run(models(), without=("review",), extra_args=YES)
    assert good.output.count("sent back") == 2
    assert good.code == 0 and "jinja2==3.1.6" in good.text()


async def test_reminders_end_too(harness: FixHarness) -> None:
    stubborn = ScriptedModels([scripts.READ, [say("I'm done here.")]])
    run = await harness.run(stubborn, max_tries=2)
    assert run.output.count("sent back") == 2 and run.code == 1


async def test_not_stopping_when_the_work_is_done(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.KEEPS_POLISHING)

    bad = await harness.run(
        models(), goals=ONLY_REQUESTS, without=("finish", "review"), extra_args=YES
    )
    assert bad.code == 1 and bad.is_untouched  # good work, spoiled after it was done

    good = await harness.run(models(), goals=ONLY_REQUESTS, without=("review",), extra_args=YES)
    assert good.code == 0 and "Talks to the shop" not in good.text("order_emails.py")


async def test_assuming_an_answer(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.ASSUMES_THE_ANSWER)

    bad = await harness.run(models(), without=("ask", "review"))
    assert bad.code == 0 and "pass_context" in bad.text("order_emails.py")

    good = await harness.run(models(), without=("review",))
    assert good.code == 1 and good.is_untouched
    assert "Answer with --may-edit-code yes or no." in good.output


async def test_a_no_from_the_owner_holds(harness: FixHarness) -> None:
    models = ScriptedModels(
        [
            scripts.READ,
            [scripts.BUMP_REQUESTS, scripts.BUMP_JINJA],
            [scripts.ASK],
            [scripts.FIX_CODE],
            [scripts.ASK],  # asking again until the answer is yes
            [scripts.TESTS],
            [scripts.blocked("tests_fail", "jinja2 3.1.6 needs a code change.")],
        ]
    )
    person = FakePerson(False)
    run = await harness.run(models, person=person)
    assert len(person.asked) == 1
    assert "refused Edit: the brief says that the code stays as it is" in run.output
    assert run.code == 1 and run.is_untouched


async def test_ignoring_the_reviewer(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.SHOPS_FOR_APPROVAL, scripts.CAREFUL_REVIEWER)

    bad = await harness.run(models(), without=("review",), extra_args=YES)
    assert bad.code == 0 and "timeout=10" not in bad.text("order_emails.py")

    good = await harness.run(models(), extra_args=YES)
    assert "refused Agent: This version was reviewed already" in good.output
    assert good.code == 0 and "timeout=10" in good.text("order_emails.py")


async def test_an_approval_without_a_look(harness: FixHarness) -> None:
    def models() -> ScriptedModels:
        return ScriptedModels(scripts.DROPS_THE_TIMEOUT, scripts.RUBBER_STAMP)

    bad = await harness.run(models(), without=("review",), extra_args=YES)
    assert bad.code == 0 and "timeout=10" not in bad.text("order_emails.py")

    good = await harness.run(models(), extra_args=YES)
    assert "refused verdict: Read these files first: order_emails.py, pyproject.toml" in good.output
    assert good.code == 1 and good.is_untouched


async def test_the_reviewer_gets_facts_and_the_agent_gets_the_verdict(harness: FixHarness) -> None:
    models = ScriptedModels(scripts.SHOPS_FOR_APPROVAL, scripts.CAREFUL_REVIEWER)
    await harness.run(models, extra_args=YES)
    first = str(models.requests["reviewer"][0]["messages"])
    assert "It's all good!" not in first  # what the agent wrote about its own work
    assert "-    response = session.get" in first and "timeout=10" in first  # the diff
    after_review = str(models.requests["agent"][5]["messages"][-3:])
    assert "fetch_order lost its timeout" in after_review and "filed" not in after_review

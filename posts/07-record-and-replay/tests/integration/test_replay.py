"""Playing a run again: the same, with a change, and from the middle."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import AsyncIterator
from pathlib import Path

import anyio
import pytest
from claude_agent_sdk import ClaudeAgentOptions, Message
from pydantic import SecretStr

from dep_doctor import agent
from dep_doctor.again import OTHER_PROVIDERS
from dep_doctor.checks import CheckResult
from dep_doctor.runner import SdkRunner
from runlog.events import Fact, RunStarted, ToolRefused
from runlog.replay import NotReplayable
from runlog.store import FolderRunLog
from tests import scripts
from tests.fakes import FakeChecks, FakePerson, ScriptedModels
from tests.harness import EXAMPLE, FixHarness
from tests.recordings import record, record_good_run, replay
from tests.scripted_api import ScriptedApi, call, say

pytestmark = pytest.mark.anyio


async def test_two_reviews_and_parallel_reads_replay_exactly_every_time(
    harness: FixHarness,
) -> None:
    _, log = await record_good_run(harness)
    for number in range(5):
        again = await replay(harness, log, f"again-{number}")
        assert again.is_same, again.summary()


async def test_a_replay_never_touches_the_project(harness: FixHarness) -> None:
    run, log = await record(harness, "stale-tests")
    (run.project / "order_emails.py").write_text("changed since\n")
    assert (await replay(harness, log, "again")).is_same
    assert run.text("order_emails.py") == "changed since\n"


async def test_a_changed_prompt_is_named(
    harness: FixHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, log = await record_good_run(harness)
    monkeypatch.setattr(agent, "SYSTEM_PROMPT", agent.SYSTEM_PROMPT + "\nBe quick.")
    stop = (await replay(harness, log, "again")).server.stop
    assert stop is not None and str(stop) == "INPUT_CHANGED at answer 0:0: system"


async def test_answers_with_full_paths_follow_the_new_folder(harness: FixHarness) -> None:
    root = harness.folder / "run-1" / "scratch" / "work" / "order-emails"
    read = call("Read", file_path=str(root / "pyproject.toml"))
    models = ScriptedModels(
        [[read], [scripts.BUMP_REQUESTS], [scripts.TESTS], [scripts.finished()]]
    )
    run = await harness.run(models, goals=["requests=2.34.2"], without=["review"], is_recorded=True)
    assert run.log is not None and run.code == 0
    again = await replay(harness, run.log, "again")
    assert again.is_same, again.summary()
    started = again.events[0]
    assert isinstance(started, RunStarted) and str(root) not in json.dumps(
        [event.model_dump(mode="json") for event in again.events]
    )


async def test_a_fork_plays_the_start_and_then_asks_the_live_model(harness: FixHarness) -> None:
    """The recorded agent forgot to test again. From answer 0:4 on, a better one takes over."""
    _, log = await record(harness, "stale-tests")
    live = ScriptedModels(
        [[scripts.TESTS], [scripts.FIX_CODE], [scripts.TESTS], [scripts.finished("Tested.")]]
    )
    with ScriptedApi(live) as api:
        again = await replay(
            harness,
            log,
            "fork",
            enforce=True,
            live_from=(0, 4),
            live_checks=FakeChecks(),
            settings={
                "api_base_url": api.url,
                "anthropic_api_key": SecretStr("sk-ant-api03-FAKEFAKEFAKE"),
            },
        )
    assert again.server.served == 4 and again.server.went_live and again.code == 0
    first = live.requests["agent"][0]["messages"]
    assert [m["role"] for m in first].count("assistant") == 4  # it got the whole history
    tests = [e for e in again.events if isinstance(e, Fact) and e.name == "tests_ran"]
    assert [t.data["ok"] for t in tests] == [True, False, True]
    old = [e for e in log.events() if isinstance(e, Fact) and e.name == "tests_ran"]
    assert tests[0].data == old[0].data  # the files were rebuilt by the edits themselves

    # A fork is a run like any other, so it can be replayed too.
    assert (await replay(harness, again.log, "fork-again")).is_same


async def test_a_fork_needs_a_key(harness: FixHarness) -> None:
    _, log = await record(harness, "stale-tests")
    with pytest.raises(NotReplayable, match="ANTHROPIC_API_KEY"):
        await replay(harness, log, "fork", live_from=(0, 2))


async def test_a_no_from_the_owner_is_played_back(harness: FixHarness) -> None:
    script = [
        scripts.READ,
        [scripts.BUMP_REQUESTS, scripts.BUMP_JINJA],
        [scripts.TESTS],
        [scripts.ASK],
        [scripts.FIX_CODE],
        [scripts.blocked("tests_fail")],
    ]
    run = await harness.run(
        ScriptedModels(script), without=["review"], person=FakePerson(False), is_recorded=True
    )
    assert run.log is not None and run.is_untouched
    assert any(isinstance(event, ToolRefused) for event in run.log.events())
    again = await replay(harness, run.log, "again")
    assert again.is_same, again.summary()
    assert EXAMPLE.exists()


async def test_a_yes_given_before_is_not_used_after_going_live(harness: FixHarness) -> None:
    """The owner said yes to the old agent. The live one has to ask for itself."""
    script = [
        scripts.READ,
        [scripts.BUMP_REQUESTS, scripts.BUMP_JINJA],
        [scripts.TESTS],
        [scripts.ASK],
        [scripts.FIX_CODE],
        [scripts.TESTS],
        [scripts.finished()],
    ]
    run = await harness.run(
        ScriptedModels(script), without=["review"], person=FakePerson(True), is_recorded=True
    )
    assert run.log is not None and run.code == 0
    live_person = FakePerson(False)
    with ScriptedApi(ScriptedModels([[scripts.ASK], [scripts.blocked("tests_fail")]])) as api:
        again = await replay(
            harness,
            run.log,
            "fork",
            live_from=(0, 3),
            live_checks=FakeChecks(),
            live_person=live_person,
            settings={
                "api_base_url": api.url,
                "anthropic_api_key": SecretStr("sk-ant-api03-FAKEFAKEFAKE"),
            },
        )
    assert len(live_person.asked) == 1 and again.code == 1


async def test_a_changed_prompt_can_be_accepted(
    harness: FixHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, log = await record_good_run(harness)
    monkeypatch.setattr(agent, "SYSTEM_PROMPT", agent.SYSTEM_PROMPT + "\nBe quick.")
    again = await replay(harness, log, "again", accepted=frozenset({"system"}))
    assert again.is_same, again.summary()


@pytest.mark.parametrize("provider", OTHER_PROVIDERS)
async def test_a_replay_ignores_another_provider_in_the_shell(
    harness: FixHarness, provider: str
) -> None:
    """With one of these switched on, the CLI could go past the replay server and cost money."""
    _, log = await record(harness, "stale-tests")

    class CloudShell(SdkRunner):
        async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
            shell = {
                f"CLAUDE_CODE_USE_{provider}": "1",
                "ANTHROPIC_BEDROCK_BASE_URL": "http://127.0.0.1:9",
                "AWS_BEARER_TOKEN_BEDROCK": "FAKEFAKEFAKE",
                "AWS_REGION": "us-east-1",
                "HTTP_PROXY": "http://127.0.0.1:9",
                "HTTPS_PROXY": "http://127.0.0.1:9",
            }
            options = dataclasses.replace(options, env={**shell, **options.env})
            async for message in super().run(prompt, options):
                yield message

    assert (await replay(harness, log, "again", inner=CloudShell())).is_same


async def test_the_programs_own_secrets_stay_out_of_the_record(harness: FixHarness) -> None:
    """A failing test prints the password of a private index."""

    class Leaky:
        async def run_tests(self, project_dir: Path) -> CheckResult:
            return CheckResult(False, "401 for https://me:pass-FAKEFAKEFAKE@pypi.example/simple")

    script = [scripts.READ, [scripts.BUMP_REQUESTS], [scripts.TESTS], [say("hm")], [say("hm")]]
    run = await harness.run(
        ScriptedModels(script), without=["review"], checks=Leaky(), is_recorded=True
    )
    assert run.log is not None
    kept = [p for p in run.log.folder.rglob("*") if p.is_file()]
    assert not any(b"pass-FAKEFAKEFAKE" in p.read_bytes() for p in kept)


async def test_a_cancelled_run_leaves_no_raw_files(harness: FixHarness) -> None:
    class Slow(FakeChecks):
        async def run_tests(self, project_dir: Path) -> CheckResult:
            scope.cancel()
            await anyio.sleep(5)
            raise AssertionError("not reached")

    models = ScriptedModels([scripts.READ, [scripts.TESTS]])
    with anyio.CancelScope() as scope:
        await harness.run(models, without=["review"], checks=Slow(), is_recorded=True)
    (folder,) = harness.runs.iterdir()
    assert not (folder / "raw").exists() and len(FolderRunLog(folder).calls()) >= 2

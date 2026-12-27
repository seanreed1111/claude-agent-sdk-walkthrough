"""What ends up in a record, also when things go wrong. Uses the generic package alone."""

from __future__ import annotations

import dataclasses
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import pytest
from claude_agent_sdk import (
    AgentDefinition,
    ClaudeAgentOptions,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
)

from dep_doctor.again import close_dead_runs, read_in
from runlog.events import (
    AgentStopped,
    AnyEvent,
    RunEnded,
    Thinking,
    ToolFailed,
    ToolFinished,
    ToolRefused,
    ToolRejected,
    ToolRequested,
)
from runlog.recorder import Recorder, new_run_id
from runlog.redact import MASK, Redactor
from runlog.replay import NotReplayable, ReplayServer, Stop
from runlog.rules import GENERIC_RULES
from runlog.show import timeline
from runlog.store import FolderRunLog
from runlog.wire import Body
from tests.fakes import FAKE_KEY
from tests.harness import LocalRunner
from tests.scripted_api import Block, ScriptedApi, call, say

pytestmark = pytest.mark.anyio
FOUND_KEY = "sk-ant-api03-FAKEFAKEFAKE-in-a-file"


class NoProbe:
    def version(self) -> str:
        return "-"

    def files(self) -> dict[str, bytes]:
        return {}

    def open_items(self) -> list[str]:
        return ["something"]


class Lab:
    """A recorder around a plain agent with ``Read`` and two kinds of helper."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.count = 0

    def options(self, cwd: Path, **more: Any) -> ClaudeAgentOptions:
        helper = AgentDefinition(description="reads", prompt="HELPER", tools=["Read"])
        options = ClaudeAgentOptions(
            system_prompt="lab",
            cwd=cwd,
            setting_sources=[],
            tools=["Read", "Agent"],
            allowed_tools=["Read"],
            agents={"helper": helper},
            env={
                "ANTHROPIC_API_KEY": FAKE_KEY.get_secret_value(),
                "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            },
        )
        return dataclasses.replace(options, **more)

    async def run(self, url: str, **more: Any) -> FolderRunLog:
        self.count += 1
        cwd = self.folder / f"cwd-{self.count}"
        cwd.mkdir()
        (cwd / "a.txt").write_text(f"hello\nkey={FOUND_KEY}\n")
        (cwd / "b.txt").write_text("other\n")
        run_id = new_run_id()
        log = FolderRunLog(self.folder / "runs" / run_id)
        recorder = Recorder(log, run_id, Redactor([FAKE_KEY]), GENERIC_RULES)
        recorder.start({}, str(cwd), NoProbe())
        options = recorder.wrap(self.options(cwd, **more))
        runner = LocalRunner(url, self.folder / f"config-{self.count}")
        async for message in runner.run("go", options):
            recorder.see(message)
        recorder.finish(report={}, is_delivered=False, crash=None)
        recorder.close()
        return log


@pytest.fixture
def lab(tmp_path: Path) -> Lab:
    return Lab(tmp_path)


def of(kind: type[AnyEvent], log: FolderRunLog) -> list[Any]:
    return [event for event in log.events() if isinstance(event, kind)]


def script(*turns: list[Block]) -> Any:
    def model(body: dict[str, Any]) -> list[Block]:
        done = sum(m["role"] == "assistant" for m in body["messages"])
        return turns[min(done, len(turns) - 1)]

    return model


async def test_calls_that_no_hook_hears_of_are_on_record(lab: Lab) -> None:
    turn = [call("Nope", x=1), call("Read", wrong="a"), call("Read", file_path="gone.txt")]
    with ScriptedApi(script(turn, [say("bye")])) as api:
        log = await lab.run(api.url)
    assert [event.tool for event in of(ToolRejected, log)] == ["Nope", "Read"]
    assert "No such tool" in of(ToolRejected, log)[0].reason
    assert [event.tool for event in of(ToolRequested, log)] == ["Read"]
    assert "does not exist" in of(ToolFailed, log)[0].error


async def test_secrets_are_gone_once_the_run_is_read_in(lab: Lab) -> None:
    with ScriptedApi(script([call("Read", file_path="a.txt")], [say("bye")])) as api:
        log = await lab.run(api.url)
    kept = [path for path in log.folder.rglob("*") if path.is_file()]
    text = "\n".join(path.read_text() for path in kept)
    assert FOUND_KEY not in text and FAKE_KEY.get_secret_value() not in text
    assert MASK in text and "hello" in text
    assert not log.raw.exists() and log.folder.stat().st_mode & 0o077 == 0


def two_helpers(slow: str) -> Any:
    """Two helpers side by side. ``slow`` is the one whose answers take longer."""

    def model(body: dict[str, Any]) -> list[Block]:
        done = sum(m["role"] == "assistant" for m in body["messages"])
        prompt = json.dumps(body["messages"][0])
        if "HELPER" not in json.dumps(body["system"]):
            helpers = [
                call("Agent", description=n, subagent_type="helper", prompt=f"open {n}.txt")
                for n in ("a", "b")
            ]
            return [helpers, [say("bye")]][min(done, 1)]
        name = "a" if "open a.txt" in prompt else "b"
        if name == slow:
            time.sleep(0.15)
        return [[call("Read", file_path=f"{name}.txt")], [say(f"read {name}")]][min(done, 1)]

    return model


@asynccontextmanager
async def replaying(log: FolderRunLog, folder: str) -> AsyncIterator[ReplayServer]:
    async with ReplayServer(log, folder).running() as server:
        yield server


@pytest.mark.parametrize("slow", ["a", "b"])
async def test_agents_side_by_side_are_told_apart(lab: Lab, slow: str) -> None:
    with ScriptedApi(two_helpers(slow)) as api:
        log = await lab.run(api.url)
    calls = log.calls()
    assert sorted((c.conversation, c.position) for c in calls) == [
        (0, 0),
        (0, 1),
        (1, 0),
        (1, 1),
        (2, 0),
        (2, 1),
    ]
    for number in (1, 2):
        said = [log.get(c.request) + log.get(c.response) for c in calls if c.conversation == number]
        assert len({"open a.txt" in text for text in said}) == 1  # never mixed up
    assert {event.last_message for event in of(AgentStopped, log)} == {"read a", "read b"}

    async with replaying(log, str(lab.folder / "cwd-2")) as server:
        again = await lab.run(server.url)
    assert server.stop is None and server.served == 6
    assert {e.last_message for e in of(AgentStopped, again)} == {"read a", "read b"}


async def test_thinking_survives_for_the_agent_and_its_helper(lab: Lab) -> None:
    def model(body: dict[str, Any]) -> list[Block]:
        done = sum(m["role"] == "assistant" for m in body["messages"])
        is_helper = "HELPER" in json.dumps(body["system"])
        who = "helper" if is_helper else "main"
        thought = {"type": "thinking", "thinking": f"{who} ponders", "signature": f"sig-{who}"}
        step = (
            call("Read", file_path="a.txt")
            if is_helper
            else call("Agent", description="d", subagent_type="helper", prompt="open a.txt")
        )
        return [[thought, step], [say("bye")]][min(done, 1)]

    with ScriptedApi(model) as api:
        log = await lab.run(api.url)
    assert all(c.has_all_thinking for c in log.calls())
    text = "".join(log.get(c.response) for c in log.calls())
    assert "main ponders" in text and "helper ponders" in text
    seen: list[dict[str, Any]] = []

    class Listening(ReplayServer):
        def answer(self, request: Body) -> Body | Stop | None:
            seen.append(request)
            return super().answer(request)

    async with Listening(log, str(lab.folder / "cwd-2")).running() as server:
        await lab.run(server.url)
    assert server.stop is None
    assert "main ponders" in json.dumps(seen[-1])  # it went back to the "model" whole


async def test_a_retry_is_one_answer_with_a_failed_attempt(lab: Lab) -> None:
    tries = 0

    def model(body: dict[str, Any]) -> list[Block] | int:
        nonlocal tries
        tries += 1
        return 529 if tries == 1 else [say("bye")]

    with ScriptedApi(model) as api:
        # The harness allows no retries, so the CLI's second try has to be allowed here.
        LocalRunner.retries = "2"
        try:
            log = await lab.run(api.url)
        finally:
            LocalRunner.retries = "0"
    assert [(c.position, c.failed_attempts) for c in log.calls()] == [(0, 1)]


async def test_a_helpers_steps_are_not_put_down_to_the_main_agent(lab: Lab) -> None:
    def model(body: dict[str, Any]) -> list[Block]:
        done = sum(m["role"] == "assistant" for m in body["messages"])
        if "HELPER" in json.dumps(body["system"]):
            thought = {"type": "thinking", "thinking": "hm", "signature": "s"}
            return [[thought, call("Nope", x=1)], [say("done")]][min(done, 1)]
        helper = call("Agent", description="d", subagent_type="helper", prompt="go")
        return [[helper], [say("bye")]][min(done, 1)]

    with ScriptedApi(model) as api:
        log = await lab.run(api.url)
    (stopped,), (rejected,), (thought,) = (
        of(AgentStopped, log),
        of(ToolRejected, log),
        of(Thinking, log),
    )
    assert stopped.agent and rejected.agent == thought.agent == stopped.agent


async def test_every_call_gets_an_outcome(lab: Lab) -> None:
    async def old_style(data: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        assert data["hook_event_name"] == "PreToolUse"
        is_b = str(data["tool_input"].get("file_path")).endswith("b.txt")
        return {"decision": "block", "reason": "not b"} if is_b else {}

    turn = [
        call("Read", file_path="a.txt"),
        call("Read", file_path="b.txt"),
        call("Read", file_path="/etc/hostname"),  # outside the folder: the CLI's own rules
    ]
    with ScriptedApi(script(turn, [say("bye")])) as api:
        log = await lab.run(
            api.url,
            hooks={"PreToolUse": [HookMatcher(hooks=[old_style])]},
            allowed_tools=["Read(./**)"],
        )
    asked = {event.call_id for event in of(ToolRequested, log)}
    kinds = (ToolFinished, ToolFailed, ToolRefused, ToolRejected)
    settled = {event.call_id for kind in kinds for event in of(kind, log)}
    assert len(asked) == 3 and asked == settled
    assert [event.reason for event in of(ToolRefused, log)] == ["not b"]


async def test_two_helpers_with_the_same_words(lab: Lab) -> None:
    first = threading.Event()

    def model(body: dict[str, Any]) -> list[Block]:
        done = sum(m["role"] == "assistant" for m in body["messages"])
        if "HELPER" not in json.dumps(body["system"]):
            helper = call("Agent", description="d", subagent_type="helper", prompt="go")
            return [[helper, helper], [say("bye")]][min(done, 1)]
        if done == 0 and not first.is_set():
            first.set()
            time.sleep(0.2)  # whoever asks first is answered last
        return [[call("Read", file_path="b.txt")], [say("done")]][min(done, 1)]

    with ScriptedApi(model) as api:
        log = await lab.run(api.url)
    async with replaying(log, str(lab.folder / "cwd-2")) as server:
        await lab.run(server.url)
    assert server.stop is None and server.served == 6


async def test_a_running_record_is_left_alone(lab: Lab) -> None:
    log = FolderRunLog(lab.folder / "runs" / new_run_id())
    log.begin()
    (log.raw / "x.request.json").write_text("{}")
    same = FolderRunLog(log.folder)
    assert same.is_being_written()
    with pytest.raises(NotReplayable, match="still going on"):
        read_in(same, Redactor())
    assert (log.raw / "x.request.json").exists()
    log.end()
    assert not same.is_being_written()


CHILD = """
import sys, anyio
from pathlib import Path
from tests.integration.test_recorder import Lab
async def main():
    lab = Lab(Path(sys.argv[1]))
    await lab.run(sys.argv[2])
anyio.run(main)
"""


async def test_a_killed_program_leaves_a_readable_record(lab: Lab) -> None:
    """The second answer never comes, and the program is killed while it waits."""

    def model(body: dict[str, Any]) -> list[Block]:
        if any(m["role"] == "assistant" for m in body["messages"]):
            time.sleep(3)
            return [say("too late")]
        return [call("Read", file_path="b.txt")]

    with ScriptedApi(model) as api:
        root = str(Path(__file__).parents[2])
        child = subprocess.Popen(  # noqa: ASYNC220
            [sys.executable, "-c", CHILD, str(lab.folder), api.url],
            cwd=root,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        deadline = time.monotonic() + 20
        while len(api.requests) < 2 and time.monotonic() < deadline:  # noqa: ASYNC110
            await anyio.sleep(0.05)
        os.killpg(child.pid, signal.SIGKILL)  # the CLI too, as when a container dies
        child.wait()
    log = FolderRunLog(next((lab.folder / "runs").iterdir()))
    assert of(ToolFinished, log) and not of(RunEnded, log)
    assert "the program was cut off" in list(timeline(log.events()))[-1]
    assert log.raw.exists()  # nobody could clean up

    with (log.folder / "events.jsonl").open("a") as file:
        file.write('{"seq": 99, "ki')  # the worst place to be killed
    closed = close_dead_runs(lab.folder / "runs", Redactor([FAKE_KEY]))
    ((session_id, cut),) = closed.values()
    assert session_id and cut.code == "RUN_CUT_OFF"
    assert not log.raw.exists() and [(c.conversation, c.position) for c in log.calls()] == [(0, 0)]
    assert log.events()[-1] == cut
    assert close_dead_runs(lab.folder / "runs", Redactor()) == {}  # said once

"""What the SDK does by itself. Tests of the SDK, not of this code.

The design rests on these facts. Run this file first after raising a pin.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any
from uuid import uuid4

import anyio
import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    HookMatcher,
    InMemorySessionStore,
    MirrorErrorMessage,
    ResultMessage,
    SessionKey,
    SessionStoreEntry,
    query,
)

from tests.fakes import FAKE_KEY
from tests.scripted_api import (
    ScriptedApi,
    call,
    say,
    tool_results,
    user_texts,
    write_slowly,
)

pytestmark = pytest.mark.anyio


class Lab:
    """One folder, one config folder, one scripted model."""

    def __init__(self, api: ScriptedApi, root: Path) -> None:
        self.api = api
        self.config = root / "config"
        self.folder = root / "project"
        self.folder.mkdir()
        self.store = InMemorySessionStore()

    def options(self, *, has_store: bool = True, **changes: Any) -> ClaudeAgentOptions:
        env = {
            "ANTHROPIC_API_KEY": FAKE_KEY.get_secret_value(),
            "CLAUDE_CONFIG_DIR": str(self.config),
            **self.api.env(),
        }
        options = ClaudeAgentOptions(
            cwd=self.folder, setting_sources=[], tools=["Glob"], allowed_tools=["Glob"], env=env
        )
        if has_store:
            options.session_store = self.store
        return dataclasses.replace(options, **changes)

    async def ask(self, text: str, **changes: Any) -> ResultMessage:
        """``query()``, read to the end."""
        result = None
        with suppress(ClaudeSDKError):  # raised after an error result
            async for message in query(prompt=text, options=self.options(**changes)):
                if isinstance(message, ResultMessage):
                    result = message
        assert result is not None
        return result

    async def ask_client(self, text: str, **changes: Any) -> ResultMessage:
        """``ClaudeSDKClient``, closed at its first result."""
        async with ClaudeSDKClient(self.options(**changes)) as client:
            await client.query(text)
            async for message in client.receive_response():
                if isinstance(message, ResultMessage):
                    return message
        raise AssertionError("no result")

    def seen(self) -> list[str]:
        """The user's messages in the newest request."""
        return user_texts(self.api.requests[-1])


@pytest.fixture
def lab(tmp_path: Path) -> Iterator[Lab]:
    with ScriptedApi() as api:
        yield Lab(api, tmp_path.resolve())


async def test_a_new_query_knows_nothing_and_a_resumed_one_does(lab: Lab) -> None:
    first = await lab.ask("one", has_store=False)
    await lab.ask("two", has_store=False)
    assert lab.seen() == ["two"]
    await lab.ask("three", has_store=False, resume=first.session_id)
    assert lab.seen() == ["one", "three"]


async def test_continue_takes_whichever_conversation_ran_last(lab: Lab) -> None:
    await lab.ask("alice", has_store=False)
    await lab.ask("bob", has_store=False)
    await lab.ask("alice again", has_store=False, continue_conversation=True)
    assert lab.seen() == ["bob", "alice again"]


@pytest.mark.parametrize("has_store", [False, True])
async def test_of_two_runs_at_once_history_keeps_one(lab: Lab, has_store: bool) -> None:
    first = await lab.ask("start", has_store=has_store)
    lab.api.model = lambda body: [write_slowly(5)]
    answers: list[ResultMessage] = []

    async def ask(text: str) -> None:
        answers.append(await lab.ask(text, has_store=has_store, resume=first.session_id))

    async with anyio.create_task_group() as group:
        group.start_soon(ask, "A")
        group.start_soon(ask, "B")
    assert [answer.subtype for answer in answers] == ["success", "success"]
    await lab.ask("next", has_store=has_store, resume=first.session_id)
    assert lab.seen() in (["start", "A", "next"], ["start", "B", "next"])


async def test_one_client_shared_by_two_users_mixes_them(lab: Lab) -> None:
    async with ClaudeSDKClient(lab.options()) as client:
        for text in ("alice", "bob"):
            await client.query(text)
            _ = [message async for message in client.receive_response()]
    assert lab.seen() == ["alice", "bob"]


async def test_you_can_choose_the_id_of_a_new_session(lab: Lab) -> None:
    session = str(uuid4())
    assert (await lab.ask("one", session_id=session)).session_id == session
    await lab.ask("two", resume=session)
    assert lab.seen() == ["one", "two"]


async def test_a_store_is_enough_to_resume(lab: Lab) -> None:
    first = await lab.ask("one")
    shutil.rmtree(lab.config)
    await lab.ask("two", resume=first.session_id)
    assert lab.seen() == ["one", "two"]
    assert not list(lab.config.rglob(f"{first.session_id}.jsonl"))


async def test_a_store_that_says_no_is_not_the_last_word(lab: Lab) -> None:
    """The trap: with nothing in the store, the SDK takes the transcript from the disk."""
    first = await lab.ask("ALICE-SECRET")
    bobs_store = InMemorySessionStore()
    await lab.ask("bob", resume=first.session_id, session_store=bobs_store)
    assert lab.seen() == ["ALICE-SECRET", "bob"]
    # An empty config folder closes it.
    env = {**lab.options().env, "CLAUDE_CONFIG_DIR": str(lab.config / "empty")}
    options = lab.options(resume=first.session_id, session_store=InMemorySessionStore(), env=env)
    with pytest.raises(ClaudeSDKError, match="No conversation found"):
        _ = [message async for message in query(prompt="bob", options=options)]


async def test_a_transcript_belongs_to_its_folder(lab: Lab, tmp_path: Path) -> None:
    first = await lab.ask("one")
    shutil.rmtree(lab.config)
    options = lab.options(resume=first.session_id, cwd=tmp_path)
    with pytest.raises(ClaudeSDKError, match="No conversation found"):
        _ = [message async for message in query(prompt="two", options=options)]


class FullDisk(InMemorySessionStore):
    calls = 0

    async def append(self, key: SessionKey, entries: list[SessionStoreEntry]) -> None:
        self.calls += 1
        raise OSError("no space left on device")


async def test_a_failed_save_is_a_message_and_not_an_error(lab: Lab) -> None:
    first = await lab.ask("one")
    disk = FullDisk()
    disk._store = lab.store._store  # it can still be read
    options = lab.options(resume=first.session_id, session_store=disk)
    seen = [message async for message in query(prompt="two", options=options)]
    kinds = [type(message) for message in seen]
    assert disk.calls >= 3
    assert kinds.index(MirrorErrorMessage) < kinds.index(ResultMessage)
    await lab.ask("three", resume=first.session_id)
    assert lab.seen() == ["one", "three"]


async def test_run_limits_start_again_with_every_message(lab: Lab) -> None:
    first = await lab.ask("one")
    for _ in range(3):  # the conversation has now cost more than the budget below
        spent = (await lab.ask("more", resume=first.session_id)).total_cost_usd
    assert spent is not None
    lab.api.model = lambda body: (
        [call("Glob", pattern="*")] if len(tool_results(body)) < 2 else [say("done")]
    )
    result = await lab.ask("two", resume=first.session_id, max_budget_usd=spent - 0.001)
    assert result.subtype == "success"
    assert result.total_cost_usd is not None and result.total_cost_usd > spent


async def test_what_the_reported_cost_covers_depends_on_how_the_run_ends(lab: Lab) -> None:
    first = await lab.ask("one")
    cost = first.total_cost_usd
    assert cost is not None
    second = await lab.ask("two", resume=first.session_id)
    assert second.total_cost_usd == pytest.approx(2 * cost)  # the whole conversation

    session = str(uuid4())
    await lab.ask_client("one", session_id=session)
    again = await lab.ask_client("two", resume=session)
    assert again.total_cost_usd == pytest.approx(cost)  # this message
    assert lab.seen() == ["one", "two"]


async def test_an_interrupted_run_reports_its_cost(lab: Lab) -> None:
    lab.api.model = lambda body: [write_slowly(100)]
    async with ClaudeSDKClient(lab.options()) as client:
        await client.query("one")
        while not lab.api.requests:  # noqa: ASYNC110
            await anyio.sleep(0.02)
        await anyio.sleep(0.3)
        with anyio.fail_after(2):
            await client.interrupt()
            seen = [message async for message in client.receive_response()]
    result = seen[-1]
    assert isinstance(result, ResultMessage)
    assert result.is_error and result.total_cost_usd


async def test_interrupt_alone_hangs_when_nobody_reads(lab: Lab) -> None:
    lab.api.model = lambda body: [write_slowly(1000, 0, "x")]
    async with ClaudeSDKClient(lab.options(include_partial_messages=True)) as client:
        await client.query("one")
        while not lab.api.requests:  # noqa: ASYNC110
            await anyio.sleep(0.02)
        await anyio.sleep(0.5)
        with anyio.move_on_after(1) as alone:
            await client.interrupt()
        assert alone.cancelled_caught
        with anyio.fail_after(5):
            seen = [message async for message in client.receive_response()]
    assert isinstance(seen[-1], ResultMessage)


async def test_prompts_are_not_plain_text_by_default(lab: Lab, tmp_path: Path) -> None:
    (tmp_path / "bob.txt").write_text("BOBS-SECRET")
    question = f"what is in @{tmp_path / 'bob.txt'} ?"
    await lab.ask(question)
    assert "BOBS-SECRET" in json.dumps(lab.api.requests)
    count = len(lab.api.requests)
    await lab.ask("/cost")
    assert len(lab.api.requests) == count  # a command: the model never saw it

    lab.api.requests.clear()
    await lab.ask(question, verbatim_prompts=True)
    await lab.ask("/cost", verbatim_prompts=True)
    assert len(lab.api.requests) == 2
    assert "BOBS-SECRET" not in json.dumps(lab.api.requests)


async def test_a_conversation_keeps_its_first_instructions(lab: Lab) -> None:
    first = await lab.ask("one", system_prompt="OLD-PROMPT")
    await lab.ask("two", resume=first.session_id, system_prompt="NEW-PROMPT")
    assert "OLD-PROMPT" in json.dumps(lab.api.requests[-1]["system"])

    def fresh(text: str) -> dict[str, Any]:
        return {"type": "custom", "prompt": text, "snapshot": False}

    first = await lab.ask("one", system_prompt=fresh("OLD-PROMPT"))
    await lab.ask("two", resume=first.session_id, system_prompt=fresh("NEW-PROMPT"))
    assert "NEW-PROMPT" in json.dumps(lab.api.requests[-1]["system"])


async def test_an_api_error_is_a_success_with_is_error(lab: Lab) -> None:
    lab.api.model = lambda body: 400
    result = await lab.ask_client("one")
    assert (result.subtype, result.is_error) == ("success", True)


async def test_hooks_see_paths_before_claude_code_expands_them(lab: Lab) -> None:
    seen: list[str] = []

    async def note(data: Any, tool_use_id: Any, context: Any) -> Any:
        seen.append(data["tool_input"]["path"])
        return {}

    lab.api.model = lambda body: (
        [say("done")]
        if tool_results(body)
        else [call("Glob", pattern="*", path="~"), call("Glob", pattern="*", path=" /etc")]
    )
    await lab.ask("go", hooks={"PreToolUse": [HookMatcher(hooks=[note])]})
    assert sorted(seen) == [" /etc", "~"]

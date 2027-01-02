"""What the SDK and its CLI do with a call that waits. Run this first after raising the pin.

The lesson relies on each of these. They were found out by trying, with claude-agent-sdk 0.2.205,
which bundles Claude Code CLI 2.1.358. None of them uses the lesson's own code.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field, replace
from typing import Any

import anyio
import anyio.lowlevel
import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    HookCallback,
    HookMatcher,
    ResultError,
    ResultMessage,
    create_sdk_mcp_server,
    tool,
)

from approvals_that_wait.lab import Lab
from approvals_that_wait.scripted_api import Block, Request, call, say
from approvals_that_wait.what_was_sent import PAY, ToolCall, prompts, tool_calls

pytestmark = pytest.mark.anyio

ALLOW, DENY, DEFER = ({"permissionDecision": word} for word in ("allow", "deny", "defer"))
BIG = call(PAY, invoice="A-1", amount=900)


@dataclass
class Does:
    """A model that makes these calls in its first turn, and then stops."""

    calls: list[Block]
    made: int = 0

    def reply(self, request: Request) -> list[Block]:
        self.made += 1
        return self.calls if self.made == 1 else [say("done")]


async def nothing() -> AsyncIterator[dict[str, Any]]:
    return
    yield


@dataclass
class Desk:
    """One home folder for several runs, as if each were a new program."""

    lab: Lab
    paid: list[str] = field(default_factory=list)
    asked: list[str | None] = field(default_factory=list)  # the ids that the hook has seen
    pays: Callable[[], Any] = lambda: anyio.lowlevel.checkpoint()

    def hook(self, decision: dict[str, Any] | Exception, **more: Any) -> dict[str, Any]:
        async def decide(_: object, call_id: str | None, __: object) -> Any:
            self.asked.append(call_id)
            if isinstance(decision, Exception):
                raise decision
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", **decision, **more}}

        return self.with_hook(decide)

    def with_hook(self, decide: HookCallback, timeout: float | None = None) -> dict[str, Any]:
        return {"hooks": {"PreToolUse": [HookMatcher(hooks=[decide], timeout=timeout)]}}

    async def run(self, prompt: str | None, **changes: Any) -> list[ResultMessage]:
        @tool("pay_invoice", "Pay.", {"invoice": str, "amount": float})
        async def pay_invoice(given: dict[str, Any]) -> dict[str, Any]:
            self.paid.append(f"{given['invoice']}: {given['amount']}")
            await self.pays()
            return {"content": [{"type": "text", "text": "Paid."}]}

        options = ClaudeAgentOptions(
            model="claude-sonnet-5-5",
            tools=[],
            mcp_servers={"bank": create_sdk_mcp_server("bank", tools=[pay_invoice])},
            permission_mode="dontAsk",
            setting_sources=[],
        )
        messages = self.lab.query(
            prompt=nothing() if prompt is None else prompt, options=replace(options, **changes)
        )
        return [message async for message in messages if isinstance(message, ResultMessage)]

    async def wait(self, **changes: Any) -> str:
        """A first run that ends with a waiting call. Returns the session."""
        (result,) = await self.run("Pay.", **self.hook(DEFER), **changes)
        assert result.deferred_tool_use is not None
        return result.session_id

    @property
    def last(self) -> Request:
        return self.lab.api.requests[-1]

    @property
    def calls(self) -> list[ToolCall]:
        return tool_calls(self.last)


@pytest.fixture
def desk() -> Iterator[Desk]:
    with Lab(Does([BIG])) as lab:
        yield Desk(lab)


# --- A call that waits ----------------------------------------------------------------------


async def test_defer_ends_the_run_and_hands_you_the_call(desk: Desk) -> None:
    (result,) = await desk.run("Pay.", **desk.hook(DEFER))
    assert result.stop_reason == "tool_deferred" and not result.is_error
    assert result.deferred_tool_use is not None
    assert result.deferred_tool_use.name == PAY
    assert result.deferred_tool_use.input == {"invoice": "A-1", "amount": 900}
    assert [result.deferred_tool_use.id] == desk.asked
    assert desk.paid == [] and len(desk.lab.api.requests) == 1


async def test_without_a_prompt_the_same_call_comes_back_to_the_hook(desk: Desk) -> None:
    session = await desk.wait()
    (result,) = await desk.run(None, resume=session, **desk.hook(ALLOW))
    assert result.session_id == session and result.result == "done"
    assert desk.asked[0] == desk.asked[1]
    assert desk.paid == ["A-1: 900"]
    assert [c.result for c in desk.calls] == ["Paid."]


async def test_the_reason_for_a_no_reaches_the_model(desk: Desk) -> None:
    session = await desk.wait()
    await desk.run(
        None, resume=session, **desk.hook(DENY, permissionDecisionReason="Wrong supplier.")
    )
    (answer,) = desk.calls
    assert answer.failed and "Wrong supplier." in answer.result
    assert desk.paid == []


async def test_it_can_wait_again_and_again(desk: Desk) -> None:
    session = await desk.wait()
    for _ in range(2):
        (result,) = await desk.run(None, resume=session, **desk.hook(DEFER))
        assert result.stop_reason == "tool_deferred"
    assert len(desk.lab.api.requests) == 1  # no model was called for that
    await desk.run(None, resume=session, **desk.hook(ALLOW))
    assert desk.paid == ["A-1: 900"]


async def test_a_prompt_while_it_still_waits_loses_the_call(desk: Desk) -> None:
    session = await desk.wait()
    await desk.run("Any news?", resume=session, **desk.hook(DEFER))
    assert "Tool result missing" in desk.calls[0].result
    await desk.run("The owner says yes.", resume=session, **desk.hook(ALLOW))
    assert desk.paid == [] and len(desk.asked) == 2  # the hook never sees it again


async def test_with_a_prompt_and_a_yes_it_runs_first(desk: Desk) -> None:
    session = await desk.wait()
    await desk.run("The owner says yes.", resume=session, **desk.hook(ALLOW))
    assert desk.paid == ["A-1: 900"]
    assert prompts(desk.last)[-1] == "The owner says yes."


async def test_the_hook_can_change_the_inputs_and_the_model_is_not_told(desk: Desk) -> None:
    session = await desk.wait()
    changed = {"updatedInput": {"invoice": "A-1", "amount": 500}}
    await desk.run(None, resume=session, **desk.hook(ALLOW, **changed))
    assert desk.paid == ["A-1: 500"]
    assert desk.calls[0].input["amount"] == 900


async def test_of_several_calls_the_first_one_waits() -> None:
    with Lab(Does([call(PAY, invoice=name, amount=900) for name in ("A", "B", "C")])) as lab:
        desk = Desk(lab)
        session = await desk.wait()
        await desk.run(None, resume=session, **desk.hook(ALLOW))
        assert desk.paid == ["A: 900"]
        first, *others = desk.calls
        assert first.result == "Paid."
        assert all("Make it again" in c.result and c.failed for c in others)


# --- Ways to pay without a yes, or twice ----------------------------------------------------


@pytest.mark.parametrize("is_allowed", [True, False])
async def test_resumed_without_the_hook_an_allowed_tool_runs(desk: Desk, is_allowed: bool) -> None:
    session = await desk.wait()
    await desk.run(None, resume=session, allowed_tools=[PAY] if is_allowed else [])
    assert bool(desk.paid) is is_allowed


@pytest.mark.parametrize("is_allowed", [True, False])
async def test_when_the_hook_raises_an_allowed_tool_runs(
    desk: Desk, is_allowed: bool, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.CRITICAL)
    hook = desk.hook(RuntimeError("the book is locked"))
    await desk.run("Pay.", allowed_tools=[PAY] if is_allowed else [], **hook)
    assert bool(desk.paid) is is_allowed


@pytest.mark.parametrize("is_allowed", [True, False])
async def test_when_the_hook_takes_too_long_nothing_runs(desk: Desk, is_allowed: bool) -> None:
    async def slow(*_: object) -> Any:
        await anyio.sleep(5)

    allowed = [PAY] if is_allowed else []
    await desk.run("Pay.", allowed_tools=allowed, **desk.with_hook(slow, timeout=1))
    assert desk.paid == []
    assert "did not respond before its timeout" in desk.calls[0].result


async def test_two_programs_that_resume_at_once_both_run_it(desk: Desk) -> None:
    session = await desk.wait()

    async def resume() -> None:
        await desk.run(None, resume=session, **desk.hook(ALLOW))

    async with anyio.create_task_group() as group:
        group.start_soon(resume)
        group.start_soon(resume)
    assert desk.paid == ["A-1: 900"] * 2


async def test_a_copy_of_the_session_has_the_waiting_call_too(desk: Desk) -> None:
    session = await desk.wait()
    await desk.run(None, resume=session, fork_session=True, **desk.hook(ALLOW))
    await desk.run(None, resume=session, **desk.hook(ALLOW))
    assert desk.paid == ["A-1: 900"] * 2


async def test_cut_off_in_the_middle_it_is_not_run_again(desk: Desk) -> None:
    session = await desk.wait()
    left = anyio.Event()

    async def never_comes_back() -> None:
        left.set()
        await anyio.sleep_forever()

    async def resume() -> None:
        await desk.run(None, resume=session, **desk.hook(ALLOW))

    desk.pays = never_comes_back
    async with anyio.create_task_group() as group:
        group.start_soon(resume)
        await left.wait()
        group.cancel_scope.cancel()
    assert desk.paid == ["A-1: 900"]
    asked = len(desk.asked)
    await desk.run("Go on.", resume=session, **desk.hook(ALLOW))
    assert len(desk.asked) == asked and desk.paid == ["A-1: 900"]
    assert "may or may not have completed" in desk.calls[0].result


async def test_with_nothing_open_and_no_prompt_there_is_no_result(desk: Desk) -> None:
    session = await desk.wait()
    await desk.run("Any news?", resume=session, **desk.hook(DEFER))  # loses the call
    assert await desk.run(None, resume=session, mcp_servers={}) == []
    assert desk.paid == []


# --- When something is missing later --------------------------------------------------------


async def test_when_the_tool_is_gone_the_call_goes_on_waiting(desk: Desk) -> None:
    session = await desk.wait()
    with pytest.raises(ResultError, match="isn't available, so its deferred call didn't run"):
        await desk.run(None, resume=session, mcp_servers={}, **desk.hook(ALLOW))
    await desk.run(None, resume=session, **desk.hook(ALLOW))
    assert desk.paid == ["A-1: 900"]


async def test_when_the_session_file_is_gone_the_call_is_gone(desk: Desk) -> None:
    session = await desk.wait()
    (kept,) = (desk.lab.home / ".claude" / "projects").rglob(f"{session}.jsonl")
    kept.unlink()
    with pytest.raises(Exception, match="No conversation found"):
        await desk.run(None, resume=session, **desk.hook(ALLOW))
    assert desk.paid == []

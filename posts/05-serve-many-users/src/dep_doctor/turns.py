"""One message, from the claim to the bill.

``Turns.open()`` refuses or claims, then starts one task that owns the agent. That task,
not the request, stops the agent, saves the outcome and frees the conversation. So a
reader that is slow, or gone, changes nothing about how a run ends.
"""

from __future__ import annotations

import logging
import math
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol
from uuid import UUID

import anyio
from anyio.streams.memory import MemoryObjectReceiveStream, MemoryObjectSendStream
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    Message,
    MirrorErrorMessage,
    ResultMessage,
    StreamEvent,
    ToolUseBlock,
)
from pydantic import SecretStr

from dep_doctor.config import Settings
from dep_doctor.models import Answered, Ended, EndReason, Event, Final, Question, Step, Text, UserId
from dep_doctor.options import build_options
from dep_doctor.osv import VulnerabilityDB
from dep_doctor.projects import find_project
from dep_doctor.pypi import PackageIndex
from dep_doctor.register import Register
from dep_doctor.tools import make_deps_server
from dep_doctor.transcripts import Transcripts

log = logging.getLogger(__name__)

STOP_SECONDS = 5
END_REASONS: dict[str, EndReason] = {
    "error_max_turns": "turn_limit",
    "error_max_budget_usd": "budget",
}


class Agent(Protocol):
    """The part of ``ClaudeSDKClient`` a turn uses."""

    async def query(self, prompt: str) -> None: ...

    def receive_response(self) -> AsyncIterator[Message]: ...

    async def interrupt(self) -> None: ...


type Connect = Callable[[ClaudeAgentOptions], AbstractAsyncContextManager[Agent]]


@dataclass
class Turn:
    """What is known about one run while it goes on."""

    id: int
    user: UserId
    conversation_id: UUID
    project_dir: Path
    text: str
    is_asked: bool = False
    is_saved: bool = True
    was_stopped: EndReason | None = None
    result: ResultMessage | None = None

    def note(self, message: Message) -> None:
        if isinstance(message, MirrorErrorMessage):
            self.is_saved = False
        elif isinstance(message, ResultMessage):
            self.result = message

    def final(self) -> Final:
        result = self.result
        if result is None:
            # Never asked: free. Asked, and no word about the cost: unknown.
            cost = None if self.is_asked else 0.0
            return Ended(reason=self.was_stopped or "crashed", cost_usd=cost)
        if not result.is_error:
            return Answered(
                text=result.result or "",
                cost_usd=result.total_cost_usd or 0.0,
                is_saved=self.is_saved,
            )
        # An API error has subtype "success" and is_error=True, so is_error decides.
        reason = self.was_stopped or END_REASONS.get(result.subtype, "api_error")
        return Ended(reason=reason, cost_usd=result.total_cost_usd)


def events_of(message: Message) -> Iterator[Event]:
    """What a client gets to see. Tool inputs stay here: they hold the server's paths."""
    if isinstance(message, StreamEvent):
        delta = message.event.get("delta", {})
        if delta.get("type") == "text_delta":
            yield Text(text=delta["text"])
    elif isinstance(message, AssistantMessage):
        for block in message.content:
            if isinstance(block, ToolUseBlock) and block.name != "ToolSearch":
                yield Step(tool=block.name.rpartition("__")[2])


class Turns:
    """Starts turns, and knows which ones are still open."""

    def __init__(
        self,
        settings: Settings,
        key: SecretStr,
        register: Register,
        transcripts: Transcripts,
        index: PackageIndex,
        advisories: VulnerabilityDB,
        connect: Connect,
    ) -> None:
        self._settings = settings
        self._key = key
        self._register = register
        self._transcripts = transcripts
        self._index = index
        self._advisories = advisories
        self._connect = connect
        self._open: set[int] = set()
        self._one_closed = anyio.Event()

    @asynccontextmanager
    async def open(
        self, user: UserId, conversation_id: UUID, question: Question
    ) -> AsyncIterator[MemoryObjectReceiveStream[Event]]:
        """Claim the conversation and answer. Raises ``Refused`` before any work starts."""
        conversation = await self._register.find(user, conversation_id)
        # Looked up again for every message: the folder may be gone since the last one.
        project_dir = find_project(self._settings.workspaces_dir, user, conversation.project)
        turn_id = await self._register.claim(user, conversation_id)
        turn = Turn(turn_id, user, conversation_id, project_dir, question.text)

        send, receive = anyio.create_memory_object_stream[Event](math.inf)
        self._open.add(turn.id)
        async with anyio.create_task_group() as group:
            group.start_soon(self._work, turn, send)
            with receive:
                yield receive
            # The response is over, or its reader is gone. If the agent still works, stop it.
            group.cancel_scope.cancel()

    async def idle(self) -> None:
        """Returns once every turn is settled. The server's shutdown waits for this."""
        while self._open:
            await self._one_closed.wait()

    async def _work(self, turn: Turn, send: MemoryObjectSendStream[Event]) -> None:
        """The one task that owns a run. It lets no ``Exception`` out."""
        try:
            with TemporaryDirectory(prefix="dep-doctor-", ignore_cleanup_errors=True) as folder:
                await self._converse(turn, Path(folder), send)
        except Exception:
            log.exception("turn %s crashed", turn.id)
            turn.was_stopped = "crashed"
        finally:
            with anyio.CancelScope(shield=True):
                await self._close(turn, send)

    async def _converse(
        self, turn: Turn, config_dir: Path, send: MemoryObjectSendStream[Event]
    ) -> None:
        async with AsyncExitStack() as stack:
            agent: Agent | None = None
            try:
                with anyio.move_on_after(self._settings.turn_timeout_seconds) as clock:
                    options = build_options(
                        self._settings,
                        self._key,
                        turn.project_dir,
                        config_dir,
                        make_deps_server(self._index, self._advisories),
                        self._transcripts.for_user(turn.user),
                        turn.conversation_id,
                        is_follow_up=await self._transcripts.has(turn.user, turn.conversation_id),
                    )
                    agent = await stack.enter_async_context(self._connect(options))
                    turn.is_asked = True
                    await agent.query(turn.text)
                    async for message in agent.receive_response():
                        turn.note(message)
                        for event in events_of(message):
                            _tell(send, event)
            finally:
                if turn.result is None:
                    turn.was_stopped = "timed_out" if clock.cancelled_caught else "stopped"
                    if agent is not None:
                        await _stop(agent, turn)

    async def _close(self, turn: Turn, send: MemoryObjectSendStream[Event]) -> None:
        """Settle first, answer second, so the next message is never refused as too early."""
        final = turn.final()
        if isinstance(final, Ended) and final.reason == "api_error" and turn.result is not None:
            # The client only gets the reason. What the API said is for whoever runs the server.
            log.warning("turn %s: the API refused: %s", turn.id, turn.result.result)
        try:
            outcome = final.reason if isinstance(final, Ended) else final.kind
            await self._register.settle(turn.id, outcome, final.cost_usd)
        except Exception:
            # The claim runs out by itself, and the reservation stays charged.
            log.exception("turn %s could not be settled", turn.id)
        _tell(send, final)
        send.close()
        self._open.discard(turn.id)
        self._one_closed.set()
        self._one_closed = anyio.Event()


def _tell(send: MemoryObjectSendStream[Event], event: Event) -> None:
    with suppress(anyio.BrokenResourceError):  # nobody is listening any more
        send.send_nowait(event)


async def _stop(agent: Agent, turn: Turn) -> None:
    """Interrupt the run and wait for its result, which has the cost so far."""
    try:
        with anyio.move_on_after(STOP_SECONDS, shield=True):
            async with anyio.create_task_group() as group:
                # Read while interrupting. The answer to the interrupt sits behind whatever
                # is still in the SDK's buffer, so waiting for it alone can hang.
                group.start_soon(agent.interrupt)
                async for message in agent.receive_response():
                    turn.note(message)
    except Exception:
        log.exception("turn %s did not stop cleanly", turn.id)

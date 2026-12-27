"""Answers the CLI's requests from a recording instead of from the model.

The CLI, the hooks and the tools all run for real. Only the model's part is played back. The
server compares every request with the recorded one and stops at the first that differs,
because from there on the recorded answers belong to another situation.

A fork is a replay that goes live: up to a chosen answer it plays the recording, and from
there it passes every request on to the real API.
"""

from __future__ import annotations

import json
import socket
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field

import anyio
import httpx2
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict

from runlog.events import ModelCall, RunStarted
from runlog.redact import Redactor
from runlog.store import RunLog
from runlog.wire import Body, Conversations, fingerprints, first_message_of, sse, swap_text

NOT_PASSED_ON = {"host", "content-length", "accept-encoding", "connection"}


class NotReplayable(Exception):
    """The recording lacks something that this kind of replay needs."""


class Stop(BaseModel):
    """Where the replay left the recording, and how."""

    model_config = ConfigDict(frozen=True)

    code: str  # INPUT_CHANGED: other input at a known place. NO_RECORDING: a place without one
    conversation: int
    position: int
    changed: tuple[str, ...] = ()

    def __str__(self) -> str:
        what = f": {', '.join(self.changed)}" if self.changed else ""
        return f"{self.code} at answer {self.conversation}:{self.position}{what}"


class _QuietServer(uvicorn.Server):
    """Leaves Ctrl-C to the program it runs in."""

    @contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


@dataclass
class ReplayServer:
    log: RunLog
    folder: str
    live_from: tuple[int, int] | None = None
    upstream: str = "https://api.anthropic.com"
    redactor: Redactor = field(default_factory=Redactor)
    accepted: frozenset[str] = frozenset()  # parts of the request that may differ
    served: int = 0
    stop: Stop | None = None
    went_live: bool = False
    url: str = ""
    _taken: dict[int, int] = field(default_factory=dict)  # conversation here, to recorded one

    def __post_init__(self) -> None:
        started = next(e for e in self.log.events() if isinstance(e, RunStarted))
        self._old_folder = started.folder
        self._calls = {(c.conversation, c.position): c for c in self.log.calls()}
        if not self._calls:
            raise NotReplayable("this run holds no model answers")
        if self.live_from is not None:
            if self.live_from not in self._calls:
                raise NotReplayable(f"there is no answer {self.live_from[0]}:{self.live_from[1]}")
            if not all(call.has_all_thinking for call in self._calls.values()):
                raise NotReplayable("some thinking text is missing, so a live model can't go on")
        self._here = Conversations(self.folder)
        self._first = {
            c.conversation: first_message_of(json.loads(self.log.get(c.request)), self._old_folder)
            for c in self._calls.values()
            if c.position == 0
        }

    @property
    def answers(self) -> int:
        return len(self._calls)

    def _recorded(self, conversation: int, request: Body) -> int | None:
        """Which recorded conversation this one plays. Same first message, or else next in line."""
        if conversation not in self._taken:
            free = [n for n in sorted(self._first) if n not in self._taken.values()]
            first = first_message_of(request, self.folder)
            free.sort(key=lambda n: self._first[n] != first)
            if not free:
                return None
            self._taken[conversation] = free[0]
        return self._taken[conversation]

    def answer(self, request: Body) -> Body | Stop | None:
        """The recorded answer, or why there is none, or ``None`` to ask the live model."""
        if self.stop is not None:
            return self.stop  # keep the first reason, whatever the CLI tries next
        # The recording has no secrets in it, so take them out here too before comparing.
        request = self.redactor.json(request)
        here, position = self._here.place(request)
        recorded = self._recorded(here, request)
        call = self._calls.get((recorded, position)) if recorded is not None else None
        if self.live_from is not None and (recorded, position) == self.live_from:
            self.went_live = True
        if self.went_live:
            return None
        if call is None:
            self.stop = Stop(code="NO_RECORDING", conversation=here, position=position)
            return self.stop
        if changed := self._changed(call, request):
            self.stop = Stop(
                code="INPUT_CHANGED",
                conversation=call.conversation,
                position=position,
                changed=changed,
            )
            return self.stop
        response: Body = swap_text(
            json.loads(self.log.get(call.response)), self._old_folder, self.folder
        )
        self._here.answered(here, response)
        self.served += 1
        return response

    def _changed(self, call: ModelCall, request: Body) -> tuple[str, ...]:
        now = fingerprints(request, self.folder)
        return tuple(
            name
            for name, value in call.parts.items()
            if name not in self.accepted and now.get(name) != value
        )

    def app(self) -> FastAPI:
        app = FastAPI(openapi_url=None)

        @app.post("/v1/messages")
        async def messages(request: Request) -> Response:
            body = await request.body()
            answer = self.answer(json.loads(body))
            if answer is None:
                return await self._pass_on(request, body)
            if isinstance(answer, Stop):
                # 403, because the CLI sends most other refusals again with a changed request.
                error = {"type": "permission_error", "message": f"replay stopped: {answer}"}
                return JSONResponse({"type": "error", "error": error}, 403)
            return StreamingResponse(sse(answer), media_type="text/event-stream")

        return app

    async def _pass_on(self, request: Request, body: bytes) -> Response:
        headers = {k: v for k, v in request.headers.items() if k not in NOT_PASSED_ON}
        client = httpx2.AsyncClient(timeout=httpx2.Timeout(600, connect=30))
        url = httpx2.URL(self.upstream + request.url.path, query=request.url.query.encode())
        reply = await client.send(
            client.build_request("POST", url, headers=headers, content=body), stream=True
        )

        async def stream() -> AsyncIterator[bytes]:
            try:
                async for chunk in reply.aiter_bytes():
                    yield chunk
            finally:
                await reply.aclose()
                await client.aclose()

        kind = reply.headers.get("content-type", "application/json")
        return StreamingResponse(stream(), reply.status_code, media_type=kind)

    @asynccontextmanager
    async def running(self) -> AsyncIterator[ReplayServer]:
        """Serve on a free port of this machine, and only to this machine."""
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            config = uvicorn.Config(
                self.app(), log_level="error", lifespan="off", timeout_graceful_shutdown=1
            )
            server = _QuietServer(config)
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(server.serve, [sock])
                while not server.started:  # noqa: ASYNC110 - uvicorn has no event for it
                    await anyio.sleep(0.01)
                try:
                    yield self
                finally:
                    server.should_exit = True

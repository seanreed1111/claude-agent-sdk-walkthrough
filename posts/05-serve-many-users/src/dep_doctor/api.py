"""The HTTP side: who is asking, what they get back, and which status code says no.

No ``from __future__ import annotations`` here: it would turn annotations into strings, and
FastAPI couldn't find dependencies that are defined inside a function.
"""

from collections.abc import AsyncIterable, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

import anyio
import httpx2
from anyio.streams.memory import MemoryObjectReceiveStream
from claude_agent_sdk import ClaudeSDKClient
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.sse import EventSourceResponse
from pydantic import SecretStr

from dep_doctor.config import Settings
from dep_doctor.database import Database
from dep_doctor.login import DemoLogin, Login
from dep_doctor.models import (
    Answered,
    Conversation,
    Ended,
    Event,
    NewConversation,
    Question,
    Refusal,
    RefusalKind,
    Refused,
    UserId,
)
from dep_doctor.osv import OsvDB, VulnerabilityDB
from dep_doctor.projects import find_project
from dep_doctor.pypi import PackageIndex, PyPIIndex
from dep_doctor.register import Register, SqliteRegister
from dep_doctor.transcripts import SqliteTranscripts, Transcripts
from dep_doctor.turns import Connect, Turns

STATUS: dict[RefusalKind, int] = {
    "not_found": 404,
    "busy": 409,
    "user_busy": 429,
    "daily_limit": 429,
    "server_full": 503,
}
WORTH_A_RETRY: set[RefusalKind] = {"busy", "user_busy", "server_full"}
SHUTDOWN_SECONDS = 60

type Responses = dict[int | str, dict[str, Any]]
type Events = MemoryObjectReceiveStream[Event]


@dataclass(frozen=True)
class Parts:
    """Everything that can be swapped. Each one is a Protocol, except the HTTP client."""

    login: Login
    register: Register
    transcripts: Transcripts
    index: PackageIndex
    advisories: VulnerabilityDB
    http: httpx2.AsyncClient
    connect: Connect = ClaudeSDKClient


def default_parts(settings: Settings) -> Parts:
    database = Database(settings.database_path)
    http = httpx2.AsyncClient(timeout=10.0)
    return Parts(
        login=DemoLogin(settings.demo_tokens),
        register=SqliteRegister(database, settings),
        transcripts=SqliteTranscripts(database),
        index=PyPIIndex(http),
        advisories=OsvDB(),
        http=http,
    )


async def _refuse(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, Refused)
    kind = exc.refusal.kind
    headers = {"Retry-After": "5"} if kind in WORTH_A_RETRY else None
    return JSONResponse(exc.refusal.model_dump(), STATUS[kind], headers)


def create_app(settings: Settings, key: SecretStr, parts: Parts) -> FastAPI:
    turns = Turns(
        settings,
        key,
        parts.register,
        parts.transcripts,
        parts.index,
        parts.advisories,
        parts.connect,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        # uvicorn doesn't wait for the requests it cancels. This does.
        with anyio.move_on_after(SHUTDOWN_SECONDS):
            await turns.idle()
        await parts.http.aclose()

    app = FastAPI(title="dep-doctor", lifespan=lifespan)
    app.add_exception_handler(Refused, _refuse)
    bearer = HTTPBearer(auto_error=False)

    async def current_user(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> UserId:
        user = await parts.login.user(credentials.credentials) if credentials else None
        if user is None:
            raise HTTPException(401, "log in first", {"WWW-Authenticate": "Bearer"})
        return user

    # The question is a parameter here and not in the endpoints: FastAPI would start this
    # dependency, and with it a paid run, before it turned down an invalid body.
    async def answering(
        user: Annotated[UserId, Depends(current_user)], conversation_id: UUID, question: Question
    ) -> AsyncIterator[Events]:
        async with turns.open(user, conversation_id, question) as events:
            yield events

    refusals: Responses = {code: {"model": Refusal} for code in (404, 409, 429, 503)}

    @app.post("/conversations", status_code=201, responses={404: {"model": Refusal}})
    async def start(
        user: Annotated[UserId, Depends(current_user)], new: NewConversation
    ) -> Conversation:
        find_project(settings.workspaces_dir, user, new.project)
        return await parts.register.create(user, new.project)

    @app.post(
        "/conversations/{conversation_id}/messages",
        response_model=Answered,
        responses={**refusals, 502: {"model": Ended}},
    )
    async def ask(events: Annotated[Events, Depends(answering)]) -> Answered | JSONResponse:
        final: Event = Ended(reason="crashed", cost_usd=None)
        async for event in events:
            final = event
        if isinstance(final, Answered):
            return final
        # Returned, not raised: an exception would pass through the open task group.
        return JSONResponse(final.model_dump(), 502)

    @app.post(
        "/conversations/{conversation_id}/messages/stream",
        response_class=EventSourceResponse,
        responses=refusals,
    )
    async def ask_and_watch(
        events: Annotated[Events, Depends(answering)],
    ) -> AsyncIterable[Event]:
        async for event in events:
            yield event

    return app

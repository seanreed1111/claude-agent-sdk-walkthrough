from __future__ import annotations

import itertools
from pathlib import Path
from uuid import uuid4

import pytest
from claude_agent_sdk import SessionKey, SessionStore, SessionStoreEntry
from claude_agent_sdk.testing import run_session_store_conformance

from dep_doctor.database import Database
from dep_doctor.transcripts import SqliteTranscripts

pytestmark = pytest.mark.anyio


async def test_the_sdks_own_checks_for_a_store(tmp_path: Path) -> None:
    number = itertools.count()

    def new_store() -> SessionStore:
        database = Database(tmp_path / f"{next(number)}.db")
        return SqliteTranscripts(database).for_user("alice")

    await run_session_store_conformance(new_store)


async def test_a_repeated_batch_is_stored_once(tmp_path: Path) -> None:
    store = SqliteTranscripts(Database(tmp_path / "test.db")).for_user("alice")
    key: SessionKey = {"project_key": "p", "session_id": "s"}
    one: SessionStoreEntry = {"type": "user", "uuid": "1"}
    two: SessionStoreEntry = {"type": "assistant", "uuid": "2"}
    await store.append(key, [one])
    await store.append(key, [one, two])
    assert await store.load(key) == [one, two]


async def test_users_do_not_see_each_other(tmp_path: Path) -> None:
    transcripts = SqliteTranscripts(Database(tmp_path / "test.db"))
    session = uuid4()
    key: SessionKey = {"project_key": "p", "session_id": str(session)}
    await transcripts.for_user("alice").append(key, [{"type": "user", "uuid": "1"}])
    assert await transcripts.for_user("bob").load(key) is None
    assert await transcripts.has("alice", session)
    assert not await transcripts.has("bob", session)


async def test_bookkeeping_alone_is_nothing_to_resume(tmp_path: Path) -> None:
    transcripts = SqliteTranscripts(Database(tmp_path / "test.db"))
    session = uuid4()
    key: SessionKey = {"project_key": "p", "session_id": str(session)}
    await transcripts.for_user("alice").append(key, [{"type": "queue-operation"}])
    assert not await transcripts.has("alice", session)


async def test_the_running_total_is_not_kept(tmp_path: Path) -> None:
    store = SqliteTranscripts(Database(tmp_path / "test.db")).for_user("alice")
    key: SessionKey = {"project_key": "p", "session_id": "s"}
    await store.append(key, [{"type": "user", "uuid": "1"}, {"type": "cost-state"}])
    assert await store.load(key) == [{"type": "user", "uuid": "1"}]

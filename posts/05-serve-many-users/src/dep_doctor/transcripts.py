"""Transcripts in SQLite, behind the SDK's own ``SessionStore`` Protocol."""

from __future__ import annotations

import json
import sqlite3
from typing import Protocol, cast
from uuid import UUID

from claude_agent_sdk import SessionKey, SessionStore, SessionStoreEntry

from dep_doctor.database import Database
from dep_doctor.models import UserId


class SqliteSessionStore:
    """One user's transcripts. It can't see anybody else's, whatever id it is asked for.

    ``append`` and ``load`` are all a resume needs. The SDK looks for the Protocol's other
    methods at runtime and does without them.
    """

    def __init__(self, database: Database, user: UserId) -> None:
        self._database = database
        self._user = user

    def _where(self, key: SessionKey) -> tuple[str, str, str, str]:
        return self._user, key["session_id"], key["project_key"], key.get("subpath", "")

    async def append(self, key: SessionKey, entries: list[SessionStoreEntry]) -> None:
        # The SDK repeats a batch that failed. The unique index drops what is there already.
        rows = [
            (*self._where(key), entry.get("uuid"), json.dumps(entry))
            for entry in entries
            # The conversation's running total. A run that finds one adds its own cost to it,
            # and the ledger would then charge the user for old messages again.
            if entry["type"] != "cost-state"
        ]
        await self._database.run(
            lambda connection: connection.executemany(
                "INSERT INTO transcript (owner, session_id, project_key, subpath, uuid, entry)"
                " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                rows,
            )
        )

    async def load(self, key: SessionKey) -> list[SessionStoreEntry] | None:
        def work(connection: sqlite3.Connection) -> list[SessionStoreEntry]:
            rows = connection.execute(
                "SELECT entry FROM transcript WHERE owner = ? AND session_id = ?"
                " AND project_key = ? AND subpath = ? ORDER BY seq",
                self._where(key),
            )
            return [json.loads(row["entry"]) for row in rows]

        return await self._database.run(work) or None


class Transcripts(Protocol):
    """Hands out a store per user, and knows which conversations can be resumed."""

    def for_user(self, user: UserId) -> SessionStore: ...

    async def has(self, user: UserId, session_id: UUID) -> bool: ...


class SqliteTranscripts:
    """``Transcripts`` in the same database as the register."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def for_user(self, user: UserId) -> SessionStore:
        # The cast is for the type checker, which wants the optional methods too.
        return cast(SessionStore, SqliteSessionStore(self._database, user))

    async def has(self, user: UserId, session_id: UUID) -> bool:
        """Is there a message to resume from? Bookkeeping entries alone don't count."""
        return await self._database.run(
            lambda connection: (
                connection.execute(
                    "SELECT 1 FROM transcript WHERE owner = ? AND session_id = ?"
                    " AND entry ->> 'type' IN ('user', 'assistant') LIMIT 1",
                    (user, str(session_id)),
                ).fetchone()
                is not None
            )
        )

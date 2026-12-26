"""One SQLite file for conversations, the ledger of turns, and transcripts."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import anyio.to_thread

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    project TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations (id),
    owner TEXT NOT NULL,
    started_at REAL NOT NULL,
    lease_until REAL NOT NULL,
    reserved_usd REAL NOT NULL,
    cost_usd REAL,
    outcome TEXT
);
CREATE INDEX IF NOT EXISTS turns_by_conversation ON turns (conversation_id);
CREATE INDEX IF NOT EXISTS turns_by_owner ON turns (owner, started_at);
CREATE TABLE IF NOT EXISTS transcript (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL,
    project_key TEXT NOT NULL,
    session_id TEXT NOT NULL,
    subpath TEXT NOT NULL,
    uuid TEXT,
    entry TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS transcript_entry
    ON transcript (owner, session_id, project_key, subpath, uuid) WHERE uuid IS NOT NULL;
CREATE INDEX IF NOT EXISTS transcript_by_session
    ON transcript (owner, session_id, project_key, subpath, seq);
"""


class Database:
    """Runs a function in one transaction, in a worker thread, on a connection of its own."""

    def __init__(self, path: Path) -> None:
        self._path = path
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._path, timeout=5, isolation_level=None)
        connection.row_factory = sqlite3.Row
        return connection

    def _transaction[T](self, work: Callable[[sqlite3.Connection], T]) -> T:
        with closing(self._connect()) as connection:
            # IMMEDIATE takes the write lock before the first read. So nothing another
            # process writes can slip in between a check and the insert that relies on it.
            connection.execute("BEGIN IMMEDIATE")
            try:
                result = work(connection)
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")
            return result

    async def run[T](self, work: Callable[[sqlite3.Connection], T]) -> T:
        return await anyio.to_thread.run_sync(self._transaction, work)

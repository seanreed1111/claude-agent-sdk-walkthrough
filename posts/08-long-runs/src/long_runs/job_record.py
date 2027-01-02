"""What a job has to remember when its process is gone. Used in "going further", not in the steps.

The steps keep the person's words and the protected projects in the agent object. That is enough
for a summary, and not for a restart. Here they are in a file.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import Protocol


class JobRecord(Protocol):
    """What the program knows about one job. Every write is on disk before it returns."""

    @property
    def session_id(self) -> str | None: ...

    @property
    def said(self) -> Sequence[str]: ...

    @property
    def protected(self) -> frozenset[str]: ...

    def set_session_id(self, session_id: str) -> None: ...

    def add_said(self, text: str) -> None: ...

    def add_protected(self, project: str) -> None: ...


class SqliteJobRecord:
    """One small table for all jobs. Nothing is ever changed or removed, only added."""

    def __init__(self, path: Path, job: str) -> None:
        self._path = path
        self._job = job
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS notes "
                "(id INTEGER PRIMARY KEY, job TEXT NOT NULL, kind TEXT NOT NULL, "
                "text TEXT NOT NULL)"
            )

    def _add(self, kind: str, text: str) -> None:
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute(
                "INSERT INTO notes (job, kind, text) VALUES (?, ?, ?)", (self._job, kind, text)
            )

    def _all(self, kind: str) -> list[str]:
        query = "SELECT text FROM notes WHERE job = ? AND kind = ? ORDER BY id"
        with closing(sqlite3.connect(self._path)) as db:
            return [text for (text,) in db.execute(query, (self._job, kind))]

    @property
    def session_id(self) -> str | None:
        return next(reversed(self._all("session")), None)

    @property
    def said(self) -> Sequence[str]:
        return self._all("said")

    @property
    def protected(self) -> frozenset[str]:
        return frozenset(self._all("protected"))

    def set_session_id(self, session_id: str) -> None:
        self._add("session", session_id)

    def add_said(self, text: str) -> None:
        self._add("said", text)

    def add_protected(self, project: str) -> None:
        self._add("protected", project)

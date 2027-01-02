"""The approval book: every question to the owner, and every answer, in one SQLite file.

It's on disk, so it's still there when your program isn't. The owner's side of it would be a web
page or a chat message in real life. Your program only writes questions and reads answers.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

_TABLE = """
CREATE TABLE IF NOT EXISTS requests (
    call_id     TEXT PRIMARY KEY,
    session     TEXT NOT NULL,
    question    TEXT NOT NULL,
    asked_on    TEXT NOT NULL,
    answer      INTEGER,
    reason      TEXT NOT NULL DEFAULT '',
    answered_on TEXT,
    state       TEXT NOT NULL DEFAULT 'waiting'
)
"""


@dataclass(frozen=True)
class Request:
    """One question, and what became of it."""

    call_id: str  # the tool_use_id of the call that waits
    session: str
    question: str
    asked_on: date
    answer: bool | None  # None as long as the owner hasn't answered
    reason: str
    answered_on: date | None
    state: str  # waiting, taken or done


class ApprovalBook(Protocol):
    """What your program needs of the book."""

    def ask(self, call_id: str, session: str, question: str, on: date) -> None:
        """Writes a question down. The same call a second time changes nothing."""
        ...

    def find(self, call_id: str) -> Request | None:
        """The question about one call."""
        ...

    def last_in(self, session: str) -> Request | None:
        """The newest question of a session."""
        ...

    def answered(self) -> Sequence[Request]:
        """What the owner has answered, and nobody has picked up yet."""
        ...

    def close(self, call_id: str) -> None:
        """This one is settled."""
        ...

    def take(self, call_id: str) -> bool:
        """Picks it up. True for the first one who asks, and False for everybody after."""
        ...

    def release(self, call_id: str) -> None:
        """Puts it back, for the next round."""
        ...


def _request(row: sqlite3.Row) -> Request:
    return Request(
        call_id=row["call_id"],
        session=row["session"],
        question=row["question"],
        asked_on=date.fromisoformat(row["asked_on"]),
        answer=None if row["answer"] is None else bool(row["answer"]),
        reason=row["reason"],
        answered_on=date.fromisoformat(row["answered_on"]) if row["answered_on"] else None,
        state=row["state"],
    )


class SqliteBook:
    """An ``ApprovalBook`` in a file. Several programs can use it at the same time."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self.locked_for: set[str] = set()  # the next look at these sessions fails, once
        with self._open() as db:
            db.execute(_TABLE)

    def _open(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, autocommit=True)
        db.row_factory = sqlite3.Row
        return db

    def _rows(self, where: str, *values: object) -> list[Request]:
        with self._open() as db:
            found = db.execute(f"SELECT * FROM requests {where}", values).fetchall()
        return [_request(row) for row in found]

    def _change(self, statement: str, *values: object) -> int:
        with self._open() as db:
            return db.execute(statement, values).rowcount

    # --- Your program's side

    def ask(self, call_id: str, session: str, question: str, on: date) -> None:
        self._change(
            "INSERT OR IGNORE INTO requests (call_id, session, question, asked_on) "
            "VALUES (?, ?, ?, ?)",
            call_id, session, question, on.isoformat(),
        )  # fmt: skip

    def _readable(self, found: list[Request]) -> Request | None:
        if found and found[-1].session in self.locked_for:
            self.locked_for.remove(found[-1].session)
            raise sqlite3.OperationalError("database is locked")
        return found[-1] if found else None

    def find(self, call_id: str) -> Request | None:
        return self._readable(self._rows("WHERE call_id = ?", call_id))

    def last_in(self, session: str) -> Request | None:
        return self._readable(self._rows("WHERE session = ? ORDER BY rowid", session))

    def answered(self) -> Sequence[Request]:
        return self._rows("WHERE answer IS NOT NULL AND state = 'waiting' ORDER BY rowid")

    def close(self, call_id: str) -> None:
        self._change("UPDATE requests SET state = 'done' WHERE call_id = ?", call_id)

    def take(self, call_id: str) -> bool:
        # One statement, so the database decides who was first. Looking first and writing after
        # would leave a gap, and two programs fit into it.
        taken = "UPDATE requests SET state = 'taken' WHERE call_id = ? AND state = 'waiting'"
        return self._change(taken, call_id) == 1

    def release(self, call_id: str) -> None:
        free = "UPDATE requests SET state = 'waiting' WHERE call_id = ? AND state = 'taken'"
        self._change(free, call_id)

    # --- The owner's side

    def all(self) -> Sequence[Request]:
        return self._rows("ORDER BY rowid")

    def unanswered(self) -> Sequence[Request]:
        return self._rows("WHERE answer IS NULL ORDER BY rowid")

    def answer(self, call_id: str, yes: bool, reason: str, on: date) -> None:
        self._change(
            "UPDATE requests SET answer = ?, reason = ?, answered_on = ? WHERE call_id = ?",
            yes, reason, on.isoformat(), call_id,
        )  # fmt: skip

"""Whose conversation is it, is it free, and can this user afford another message?"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from typing import Protocol
from uuid import UUID, uuid4

from dep_doctor.config import Settings
from dep_doctor.database import Database
from dep_doctor.models import Conversation, EndReason, ProjectName, Refused, UserId

DAY = 24 * 60 * 60
# Time a run may need after its timeout: to stop, close, save and settle.
LEASE_MARGIN_SECONDS = 90
ACTIVE = "outcome IS NULL AND lease_until > :now"


class Register(Protocol):
    """The program's own record of conversations and turns."""

    async def create(self, user: UserId, project: ProjectName) -> Conversation: ...

    async def find(self, user: UserId, conversation_id: UUID) -> Conversation: ...

    async def claim(self, user: UserId, conversation_id: UUID) -> int: ...

    async def settle(
        self, turn_id: int, outcome: EndReason | str, cost_usd: float | None
    ) -> None: ...


def _one(connection: sqlite3.Connection, sql: str, values: dict[str, object]) -> float:
    return float(connection.execute(sql, values).fetchone()[0])


def _find(connection: sqlite3.Connection, user: UserId, conversation_id: UUID) -> Conversation:
    row = connection.execute(
        "SELECT id, project FROM conversations WHERE id = ? AND owner = ?",
        (str(conversation_id), user),
    ).fetchone()
    if row is None:  # the same words whether it's somebody else's or nobody's
        raise Refused("not_found", "you have no such conversation")
    return Conversation(id=UUID(row["id"]), project=row["project"])


class SqliteRegister:
    """``Register`` in SQLite. Several server processes on one machine can share the file."""

    def __init__(
        self, database: Database, settings: Settings, clock: Callable[[], float] = time.time
    ) -> None:
        self._database = database
        self._settings = settings
        self._clock = clock

    async def create(self, user: UserId, project: ProjectName) -> Conversation:
        conversation = Conversation(id=uuid4(), project=project)
        row = (str(conversation.id), user, project, self._clock())
        await self._database.run(
            lambda connection: connection.execute(
                "INSERT INTO conversations VALUES (?, ?, ?, ?)", row
            )
        )
        return conversation

    async def find(self, user: UserId, conversation_id: UUID) -> Conversation:
        return await self._database.run(lambda connection: _find(connection, user, conversation_id))

    async def claim(self, user: UserId, conversation_id: UUID) -> int:
        """Every check and the claim itself, in one transaction. Returns the turn's id."""
        limits = self._settings
        now = self._clock()
        values: dict[str, object] = {
            "conversation": str(conversation_id),
            "owner": user,
            "now": now,
            "since": now - DAY,
            "lease_until": now + limits.turn_timeout_seconds + LEASE_MARGIN_SECONDS,
            "reserved": limits.max_budget_usd,
        }

        def work(connection: sqlite3.Connection) -> int:
            _find(connection, user, conversation_id)
            active = f"SELECT COUNT(*) FROM turns WHERE {ACTIVE}"
            if _one(connection, f"{active} AND conversation_id = :conversation", values):
                raise Refused("busy", "this conversation is still working on your last message")
            if _one(connection, f"{active} AND owner = :owner", values) >= (
                limits.max_parallel_per_user
            ):
                raise Refused("user_busy", "you have too many messages in progress")
            # A turn without a cost is still running, or died. Both count in full.
            spent = _one(
                connection,
                "SELECT COALESCE(SUM(COALESCE(cost_usd, reserved_usd)), 0) FROM turns "
                "WHERE owner = :owner AND started_at > :since",
                values,
            )
            if spent + limits.max_budget_usd > limits.daily_budget_usd + 1e-9:
                raise Refused("daily_limit", "you have reached your limit for 24 hours")
            if _one(connection, active, values) >= limits.max_parallel:
                raise Refused("server_full", "the server is busy, try again soon")
            cursor = connection.execute(
                "INSERT INTO turns (conversation_id, owner, started_at, lease_until, reserved_usd)"
                " VALUES (:conversation, :owner, :now, :lease_until, :reserved)",
                values,
            )
            assert cursor.lastrowid is not None
            return cursor.lastrowid

        return await self._database.run(work)

    async def settle(self, turn_id: int, outcome: EndReason | str, cost_usd: float | None) -> None:
        """Free the conversation. With no cost known, the whole reservation stays charged."""
        await self._database.run(
            lambda connection: connection.execute(
                "UPDATE turns SET outcome = ?, cost_usd = ? WHERE id = ? AND outcome IS NULL",
                (outcome, cost_usd, turn_id),
            )
        )

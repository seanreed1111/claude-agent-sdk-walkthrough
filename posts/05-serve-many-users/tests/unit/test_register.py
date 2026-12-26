from __future__ import annotations

import time
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import anyio
import pytest

import dep_doctor.register
from dep_doctor.database import Database
from dep_doctor.models import Refused
from dep_doctor.register import DAY, LEASE_MARGIN_SECONDS, SqliteRegister
from tests.fakes import make_settings

pytestmark = pytest.mark.anyio


class Clock:
    now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def register(tmp_path: Path, clock: Clock) -> SqliteRegister:
    settings = make_settings(max_budget_usd=0.25, daily_budget_usd=1, max_parallel=3)
    return SqliteRegister(Database(tmp_path / "test.db"), settings, clock)


async def refusal(register: SqliteRegister, user: str, conversation: UUID) -> str:
    with pytest.raises(Refused) as caught:
        await register.claim(user, conversation)
    return caught.value.refusal.kind


async def test_only_the_owner_finds_a_conversation(register: SqliteRegister) -> None:
    mine = await register.create("alice", "shop")
    assert await register.find("alice", mine.id) == mine
    assert await refusal(register, "bob", mine.id) == "not_found"
    assert await refusal(register, "alice", uuid4()) == "not_found"
    with pytest.raises(Refused):
        await register.find("bob", mine.id)


async def test_one_turn_at_a_time_per_conversation(register: SqliteRegister) -> None:
    mine = await register.create("alice", "shop")
    turn = await register.claim("alice", mine.id)
    assert await refusal(register, "alice", mine.id) == "busy"
    await register.settle(turn, "answered", 0.01)
    await register.claim("alice", mine.id)


async def test_a_race_has_one_winner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ten claims through each of two registers, like two server processes on one file."""
    find = dep_doctor.register._find

    def find_slowly(*args: Any) -> Any:  # room for another claim between check and insert
        time.sleep(0.01)
        return find(*args)

    monkeypatch.setattr(dep_doctor.register, "_find", find_slowly)
    settings = make_settings()
    registers = [SqliteRegister(Database(tmp_path / "test.db"), settings) for _ in range(2)]
    mine = await registers[0].create("alice", "shop")
    outcomes: list[str] = []

    async def claim(register: SqliteRegister) -> None:
        try:
            await register.claim("alice", mine.id)
            outcomes.append("won")
        except Refused as exc:
            outcomes.append(exc.refusal.kind)

    async with anyio.create_task_group() as group:
        for register in registers * 10:
            group.start_soon(claim, register)
    assert sorted(outcomes) == ["busy"] * 19 + ["won"]


async def test_limits_per_user_and_for_everybody(register: SqliteRegister) -> None:
    async def start(user: str) -> UUID:
        return (await register.create(user, "shop")).id

    for _ in range(2):
        await register.claim("alice", await start("alice"))
    assert await refusal(register, "alice", await start("alice")) == "user_busy"
    await register.claim("bob", await start("bob"))
    assert await refusal(register, "carol", await start("carol")) == "server_full"


async def test_a_day_of_money(register: SqliteRegister, clock: Clock) -> None:
    mine = await register.create("alice", "shop")
    for cost in (0.25, 0.25, 0.25):
        await register.settle(await register.claim("alice", mine.id), "answered", cost)
    await register.settle(await register.claim("alice", mine.id), "answered", 0.01)
    assert await refusal(register, "alice", mine.id) == "daily_limit"
    clock.now += DAY + 1
    await register.claim("alice", mine.id)


async def test_four_full_messages_fit_a_budget_for_four(register: SqliteRegister) -> None:
    mine = await register.create("alice", "shop")
    for _ in range(4):
        await register.settle(await register.claim("alice", mine.id), "answered", 0.25)
    assert await refusal(register, "alice", mine.id) == "daily_limit"


async def test_a_turn_that_died_frees_the_conversation_and_stays_charged(
    register: SqliteRegister, clock: Clock
) -> None:
    mine = await register.create("alice", "shop")
    for _ in range(4):  # the server is killed four times, and nobody settles
        await register.claim("alice", mine.id)
        assert await refusal(register, "alice", mine.id) == "busy"
        clock.now += make_settings().turn_timeout_seconds + LEASE_MARGIN_SECONDS + 1
    assert await refusal(register, "alice", mine.id) == "daily_limit"


async def test_an_unknown_cost_counts_in_full(register: SqliteRegister) -> None:
    mine = await register.create("alice", "shop")
    for _ in range(4):
        await register.settle(await register.claim("alice", mine.id), "crashed", None)
    assert await refusal(register, "alice", mine.id) == "daily_limit"

"""Step 7: what one message, one user and the whole server may use."""

from __future__ import annotations

import sqlite3
from typing import Any

import anyio
import pytest
from claude_agent_sdk import SessionKey, project_key_for_directory

from tests.integration.conftest import Start
from tests.scripted_api import Block, Body, call, say, user_texts, write_slowly

pytestmark = pytest.mark.anyio


def never_done(body: Body) -> list[Block]:
    """Keeps calling tools, unless the message is a different one."""
    if user_texts(body)[-1] != "loop":
        return [say(" | ".join(user_texts(body)))]
    return [call("Glob", pattern=f"*.{len(body['messages'])}")]


async def test_a_message_that_runs_out_of_money_or_turns(start: Start) -> None:
    for limit, reason in (({"max_budget_usd": 0.01}, "budget"), ({"max_turns": 3}, "turn_limit")):
        async with start(never_done, **limit) as service:
            shop = await service.alice.start("shop")
            reply = await service.alice.ask(shop, "loop")
            assert (reply.status_code, reply.json()["reason"]) == (502, reason)
            # The next message has a full budget again: the limit is per message.
            assert await service.alice.answer(shop, "hi") == "loop | hi"


async def test_the_bill_counts_each_message_once(start: Start) -> None:
    async with start() as service:
        shop = await service.alice.start("shop")
        costs = [(await service.alice.ask(shop, "hi")).json()["cost_usd"] for _ in range(3)]
        assert costs[0] > 0
        assert costs == pytest.approx([costs[0]] * 3)
        assert [turn["cost_usd"] for turn in service.turns()] == costs


async def test_a_saved_total_does_not_charge_old_messages_again(start: Start) -> None:
    """Ctrl-C reaches the CLI too. It then saves the conversation's total on its way out."""
    async with start() as service:
        shop = await service.alice.start("shop")
        first = (await service.alice.ask(shop, "hi")).json()["cost_usd"]
        store = service.parts.transcripts.for_user("alice")
        folder = service.root / "workspaces" / "alice" / "shop"
        key: SessionKey = {"project_key": project_key_for_directory(folder), "session_id": shop}
        total: Any = {  # as the CLI writes it
            "type": "cost-state",
            "sessionId": shop,
            "totalCostUSD": 0.2,
            "totalAPIDuration": 5,
            "totalAPIDurationWithoutRetries": 4,
            "totalToolDuration": 0,
            "totalLinesAdded": 0,
            "totalLinesRemoved": 0,
            "totalDuration": 103,
            "startTime": 1,
            "modelUsage": {},
            "hasUnknownModelCost": False,
        }
        await store.append(key, [total])
        second = (await service.alice.ask(shop, "hi")).json()["cost_usd"]
        assert second == pytest.approx(first)


async def test_a_daily_limit_covers_all_conversations_of_one_user(start: Start) -> None:
    async with start(daily_budget_usd=0.30, max_budget_usd=0.25) as service:
        first, second = await service.alice.start("shop"), await service.alice.start("shop")
        await service.alice.answer(first, "cheap")
        with sqlite3.connect(service.root / "service.db") as connection:
            connection.execute("UPDATE turns SET cost_usd = 0.06")
        reply = await service.alice.ask(second, "one more")
        assert (reply.status_code, reply.json()["kind"]) == (429, "daily_limit")
        assert "Retry-After" not in reply.headers
        assert await service.bob.answer(await service.bob.start("blog"), "hi") == "hi"


async def test_limits_on_how_many_agents_work_at_once(start: Start) -> None:
    slow = lambda body: [write_slowly(12)]  # noqa: E731
    async with start(slow, max_parallel=2, max_parallel_per_user=1) as service:
        shops = [await service.alice.start("shop") for _ in range(2)]
        blogs = [await service.bob.start("blog") for _ in range(2)]
        async with anyio.create_task_group() as group:
            group.start_soon(service.alice.answer, shops[0], "slow")
            await anyio.sleep(0.3)
            second = await service.alice.ask(shops[1], "slow")
            assert (second.status_code, second.json()["kind"]) == (429, "user_busy")
            group.start_soon(service.bob.answer, blogs[0], "slow")
            await anyio.sleep(0.3)
    async with start(slow, max_parallel=1, max_parallel_per_user=1) as service:
        async with anyio.create_task_group() as group:
            group.start_soon(service.alice.answer, shops[0], "slow")
            await anyio.sleep(0.3)
            full = await service.bob.ask(blogs[0], "slow")
        assert (full.status_code, full.json()["kind"]) == (503, "server_full")
        assert full.headers["Retry-After"] == "5"


async def test_refusals_have_a_status_on_the_stream_too(start: Start) -> None:
    async with start(daily_budget_usd=0.25) as service:
        shop = await service.alice.start("shop")
        path = f"/conversations/{shop}/messages/stream"
        for payload in ({"text": ""}, {"text": "x" * 4001}, {"text": "hi", "user": "bob"}, {}):
            assert (await service.alice.http.post(path, json=payload)).status_code == 422
            plain = path.removesuffix("/stream")
            assert (await service.alice.http.post(plain, json=payload)).status_code == 422
        assert service.turns() == []  # an invalid body never starts a run
        assert (await service.bob.http.post(path, json={"text": "hi"})).status_code == 404
        await service.alice.answer(shop, "hi")
        assert (await service.alice.http.post(path, json={"text": "hi"})).status_code == 429


async def test_an_api_error_is_not_an_answer(
    start: Start, caplog: pytest.LogCaptureFixture
) -> None:
    async with start(lambda body: 400) as service:
        shop = await service.alice.start("shop")
        reply = await service.alice.ask(shop, "hi")
        assert (reply.status_code, reply.json()["reason"]) == (502, "api_error")
        assert "RAW-API-ERROR" not in reply.text
        assert "RAW-API-ERROR" in caplog.text  # the details are in the server's log
        async with service.alice.watch(shop, "hi") as events:
            last = [event async for event in events][-1]
        assert last["reason"] == "api_error"

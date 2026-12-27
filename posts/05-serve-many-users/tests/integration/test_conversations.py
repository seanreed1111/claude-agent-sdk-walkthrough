"""Steps 2 to 5: remembering, privacy between users, order, and surviving a restart."""

from __future__ import annotations

import dataclasses
import shutil
import sqlite3
from pathlib import Path
from uuid import UUID, uuid4

import anyio
import pytest

from dep_doctor.api import Parts
from dep_doctor.database import Database
from dep_doctor.models import UserId
from dep_doctor.transcripts import SqliteTranscripts
from tests.fakes import BrokenDisk
from tests.integration.conftest import Start
from tests.scripted_api import Block, Body, call, say, tool_results, user_texts, write_slowly

pytestmark = pytest.mark.anyio


async def test_a_follow_up_knows_what_came_before(start: Start) -> None:
    async with start() as service:
        shop = await service.alice.start("shop")
        await service.alice.answer(shop, "first")
        assert await service.alice.answer(shop, "second") == "first | second"


async def test_every_conversation_has_its_own_memory(start: Start) -> None:
    async with start() as service:
        shop, other, blog = (
            await service.alice.start("shop"),
            await service.alice.start("shop"),
            await service.bob.start("blog"),
        )
        await service.alice.answer(shop, "alice-1")
        await service.bob.answer(blog, "bob-1")
        await service.alice.answer(other, "alice-other")
        assert await service.alice.answer(shop, "alice-2") == "alice-1 | alice-2"
        assert await service.bob.answer(blog, "bob-2") == "bob-1 | bob-2"


async def test_the_agent_uses_its_tools_on_the_right_project(start: Start) -> None:
    def model(body: Body) -> list[Block]:
        results = tool_results(body)
        if not results:
            return [
                call("Read", file_path="pyproject.toml"),
                call("mcp__deps__pypi_latest_version", name="requests"),
                call("mcp__deps__query_vulnerabilities", package="requests", version="2.25.0"),
            ]
        return [say(" ".join(results))]

    async with start(model) as service:
        text = await service.alice.answer(await service.alice.start("shop"), "audit")
        assert "requests==2.25.0" in text and "2.34.2" in text and "GHSA-j8r2" in text
        assert "flask" in await service.bob.answer(await service.bob.start("blog"), "audit")


# --- Whose conversation is it?


async def test_somebody_elses_conversation_looks_like_none_at_all(start: Start) -> None:
    async with start() as service:
        shop = await service.alice.start("shop")
        await service.alice.answer(shop, "ALICE-SECRET")
        stolen = await service.bob.ask(shop, "what did we say?")
        made_up = await service.bob.ask(str(uuid4()), "what did we say?")
        assert stolen.status_code == made_up.status_code == 404
        assert stolen.json() == made_up.json()
        assert len(service.api.requests) == 1  # no agent was started for Bob


class SaysYes(SqliteTranscripts):
    """Claims that every conversation can be resumed."""

    async def has(self, user: UserId, session_id: UUID) -> bool:
        return True


@pytest.mark.parametrize("has_two_bugs", [False, True])
async def test_two_more_walls_when_the_first_check_fails(start: Start, has_two_bugs: bool) -> None:
    """Suppose a bug let Bob claim Alice's id. The store still gives him nothing.

    With a second bug he resumes her session anyway. The SDK then looks on the disk, and
    finds an empty folder.
    """
    async with start() as service:
        shop = await service.alice.start("shop")
        await service.alice.answer(shop, "ALICE-SECRET")
        with sqlite3.connect(service.root / "service.db") as connection:
            connection.execute("UPDATE conversations SET owner = 'bob', project = 'blog'")

    def change(parts: Parts) -> Parts:
        liar = SaysYes(Database(service.root / "service.db"))
        return dataclasses.replace(parts, transcripts=liar) if has_two_bugs else parts

    async with start(change=change) as service:
        reply = await service.bob.ask(shop, "what did we say?")
        assert reply.status_code == (502 if has_two_bugs else 200)
        assert "ALICE-SECRET" not in reply.text + str(service.api.requests)


async def test_a_project_of_another_user_cannot_be_named(start: Start) -> None:
    async with start() as service:
        for name in ("blog", "../bob/blog", "..", "/etc", "Shop"):
            reply = await service.alice.http.post("/conversations", json={"project": name})
            assert reply.status_code == (404 if name == "blog" else 422), name


async def test_a_project_that_is_gone_ends_the_conversation(start: Start) -> None:
    async with start() as service:
        shop = await service.alice.start("shop")
        await service.alice.answer(shop, "first")
        shutil.rmtree(service.root / "workspaces" / "alice" / "shop")
        assert (await service.alice.ask(shop, "second")).status_code == 404


async def test_without_a_login_there_is_nothing(start: Start) -> None:
    async with start() as service:
        shop = await service.alice.start("shop")
        service.bob.http.headers["Authorization"] = "Bearer wrong"
        assert (await service.bob.ask(shop, "hi")).status_code == 401
        del service.bob.http.headers["Authorization"]
        reply = await service.bob.ask(shop, "hi")
        assert reply.status_code == 401
        assert reply.headers["WWW-Authenticate"] == "Bearer"


# --- Two messages at once


async def test_a_second_message_has_to_wait_its_turn(start: Start) -> None:
    def model(body: Body) -> list[Block]:
        is_first = user_texts(body)[-1] == "slow"
        return [write_slowly(8)] if is_first else [say(" | ".join(user_texts(body)))]

    async with start(model) as service:
        shop = await service.alice.start("shop")
        async with anyio.create_task_group() as group:
            group.start_soon(service.alice.answer, shop, "slow")
            await anyio.sleep(0.4)
            early = await service.alice.ask(shop, "early")
        assert (early.status_code, early.json()["kind"]) == (409, "busy")
        assert early.headers["Retry-After"] == "5"
        assert await service.alice.answer(shop, "later") == "slow | later"


async def test_the_next_message_is_welcome_as_soon_as_the_answer_arrives(start: Start) -> None:
    async with start() as service:
        shop = await service.alice.start("shop")
        for number in range(4):
            async with service.alice.watch(shop, f"m{number}") as events:
                async for event in events:
                    if event["kind"] == "answered":
                        break
        assert await service.alice.answer(shop, "m4") == "m0 | m1 | m2 | m3 | m4"


# --- Surviving a restart


def missing(folders: list[str]) -> bool:
    return not any(Path(folder).exists() for folder in folders)


async def test_a_conversation_survives_a_restart(start: Start) -> None:
    async with start() as service:
        shop = await service.alice.start("shop")
        await service.alice.answer(shop, "before")
        folders = [options.env["CLAUDE_CONFIG_DIR"] for options in service.options]
    assert missing(folders)
    async with start() as service:
        assert await service.alice.answer(shop, "after") == "before | after"


async def test_a_turn_that_was_not_saved_says_so(start: Start) -> None:
    disks: list[BrokenDisk] = []

    def with_broken_disk(parts: Parts) -> Parts:
        return dataclasses.replace(parts, transcripts=disks[0])

    async with start() as service:  # creates the file
        shop = await service.alice.start("shop")
    disks.append(BrokenDisk(Database(service.root / "service.db")))
    async with start(change=with_broken_disk) as service:
        await service.alice.answer(shop, "one")
        disks[0].is_full = True
        lost = (await service.alice.ask(shop, "two")).json()
        assert (lost["text"], lost["is_saved"]) == ("one | two", False)
        disks[0].is_full = False
        assert await service.alice.answer(shop, "three") == "one | three"


async def test_a_first_message_that_died_early_does_not_break_the_conversation(
    start: Start,
) -> None:
    """Bookkeeping entries without a message can't be resumed, so they don't count."""
    async with start() as service:
        shop = await service.alice.start("shop")
        with sqlite3.connect(service.root / "service.db") as connection:
            connection.execute(
                "INSERT INTO transcript (owner, project_key, session_id, subpath, entry)"
                " VALUES ('alice', 'x', ?, '', '{\"type\": \"queue-operation\"}')",
                (shop,),
            )
        assert await service.alice.answer(shop, "hello") == "hello"

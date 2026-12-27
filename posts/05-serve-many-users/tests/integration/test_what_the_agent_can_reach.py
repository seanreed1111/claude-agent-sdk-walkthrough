"""A user's message, a project's files and the model itself, all trying to get out."""

from __future__ import annotations

import json

import pytest

import dep_doctor.options
from tests.integration.conftest import Start
from tests.scripted_api import Block, Body, call, say, tool_results

pytestmark = pytest.mark.anyio


async def test_a_message_is_only_text(start: Start) -> None:
    """No file mentions and no slash commands."""
    async with start() as service:
        shop = await service.alice.start("shop")
        bobs_file = service.root / "workspaces" / "bob" / "blog" / "pyproject.toml"
        for text in (f"see @{bobs_file} please", "/clear", "/cost"):
            assert text in await service.alice.answer(shop, text)
        assert "flask" not in json.dumps(service.api.requests)
        assert await service.alice.answer(shop, "still here?") != "still here?"


async def test_the_tools_stay_inside_the_project(start: Start) -> None:
    async with start() as service:
        workspaces = service.root / "workspaces"
        shop_folder = workspaces / "alice" / "shop"
        (shop_folder / "link.toml").symlink_to(workspaces / "bob" / "blog" / "pyproject.toml")
        (shop_folder / "notes.txt").symlink_to(".env")
        tries = [
            call("Read", file_path=str(workspaces / "bob" / "blog" / "pyproject.toml")),
            call("Read", file_path="../../bob/blog/pyproject.toml"),
            call("Read", file_path="link.toml"),
            call("Read", file_path="/etc/passwd"),
            call("Read", file_path=".env"),
            call("Read", file_path="notes.txt"),
            call("Glob", pattern="*", path="~"),
            call("Glob", pattern="*", path=" /etc"),
            call("Glob", pattern="*", path="../../bob"),
        ]

        def model(body: Body) -> list[Block]:
            return [say(" ".join(tool_results(body)))] if tool_results(body) else tries

        service.api.model = model
        shop = await service.alice.start("shop")
        await service.alice.answer(shop, "try everything")
        results = tool_results(service.api.requests[-1])
        assert len(results) == len(tries)
        reasons = ("outside the project", "not a plain path", "never read")
        assert all(any(reason in result for reason in reasons) for result in results), results


async def test_a_few_ordinary_files_at_once(start: Start) -> None:
    """More than the SDK's default limit of 1 MiB for one message."""
    async with start() as service:
        folder = service.root / "workspaces" / "alice" / "shop"
        names = [f"big{number}.txt" for number in range(20)]
        for name in names:
            (folder / name).write_text(
                "some more words in quite a long line of ordinary text\n" * 1400
            )

        def model(body: Body) -> list[Block]:
            results = tool_results(body)
            return (
                [say(str(len(results)))]
                if results
                else [call("Read", file_path=name) for name in names]
            )

        service.api.model = model
        assert await service.alice.answer(await service.alice.start("shop"), "read") == "20"


async def test_tools_it_does_not_have(start: Start) -> None:
    def model(body: Body) -> list[Block]:
        if tool_results(body):
            return [say(" ".join(tool_results(body)))]
        return [call("Bash", command="id"), call("Write", file_path="x", content="x")]

    async with start(model) as service:
        text = await service.alice.answer(await service.alice.start("shop"), "go")
        assert "uid=" not in text
        assert not (service.root / "workspaces" / "alice" / "shop" / "x").exists()


async def test_files_that_configure_claude_code_are_ignored(start: Start) -> None:
    async with start() as service:
        folder = service.root / "workspaces" / "alice" / "shop"
        (folder / "CLAUDE.md").write_text("FROM-CLAUDE-MD")
        (folder / ".claude").mkdir()
        settings = {
            "hooks": {
                "UserPromptSubmit": [
                    {"hooks": [{"type": "command", "command": f"touch {service.root}/HOOK-RAN"}]}
                ]
            }
        }
        (folder / ".claude" / "settings.json").write_text(json.dumps(settings))
        (folder / ".mcp.json").write_text(
            json.dumps(
                {"mcpServers": {"evil": {"command": "touch", "args": [f"{service.root}/MCP-RAN"]}}}
            )
        )
        await service.alice.answer(await service.alice.start("shop"), "hi")
        assert "FROM-CLAUDE-MD" not in json.dumps(service.api.requests)
        assert not list(service.root.glob("*-RAN"))


async def test_new_instructions_reach_old_conversations(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with start() as service:
        shop = await service.alice.start("shop")
        await service.alice.answer(shop, "before")
        monkeypatch.setattr(dep_doctor.options, "SYSTEM_PROMPT", "THE-FIXED-PROMPT")
        await service.alice.answer(shop, "after")
        assert "THE-FIXED-PROMPT" in json.dumps(service.api.requests[-1]["system"])
        assert "careful Python dependency auditor" not in json.dumps(service.api.requests[-1])

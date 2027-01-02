"""The agent's four tools, in an MCP server that runs inside this process."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool

from long_runs.drive import NoSuchFolder, SharedDrive

LIST = "mcp__drive__list_folders"
INSPECT = "mcp__drive__inspect_folder"
DELETE = "mcp__drive__delete_folder"
KEEP = "mcp__drive__keep_folder"
ALL_TOOLS = (LIST, INSPECT, DELETE, KEEP)

Result = dict[str, Any]


async def _answer(text: Awaitable[str]) -> Result:
    """The text as a tool result. A wrong name is an answer the model can work with."""
    try:
        return {"content": [{"type": "text", "text": await text}]}
    except NoSuchFolder as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "is_error": True}


def drive_server(drive: SharedDrive, *, lists_undecided: bool = False) -> McpSdkServerConfig:
    """``lists_undecided`` is for "going further": the list then leaves out what has a decision."""
    which = "without a decision" if lists_undecided else "that is still on the shared drive"

    @tool("list_folders", f"List every folder {which}.", {})
    async def list_folders(_: dict[str, Any]) -> Result:
        decided = {d.folder for d in drive.decisions} if lists_undecided else set()
        names = [name for name in drive.names() if name not in decided]
        nothing = "(none: every folder has a decision)" if lists_undecided else "(none)"
        return {"content": [{"type": "text", "text": "\n".join(names) or nothing}]}

    @tool("inspect_folder", "Show a folder's project, last use, note and files.", {"name": str})
    async def inspect_folder(given: dict[str, Any]) -> Result:
        return await _answer(drive.inspect(given["name"]))

    @tool("delete_folder", "Delete a folder for good. Inspect it first.", {"name": str})
    async def delete_folder(given: dict[str, Any]) -> Result:
        async def delete() -> str:
            await drive.delete(given["name"])
            return f"Deleted {given['name']}."

        return await _answer(delete())

    @tool(
        "keep_folder",
        "Record that a folder stays, and why. Every folder needs a decision.",
        {"name": str, "reason": str},
    )
    async def keep_folder(given: dict[str, Any]) -> Result:
        async def keep() -> str:
            await drive.keep(given["name"], given["reason"])
            return f"Kept {given['name']}."

        return await _answer(keep())

    return create_sdk_mcp_server(
        "drive", tools=[list_folders, inspect_folder, delete_folder, keep_folder]
    )

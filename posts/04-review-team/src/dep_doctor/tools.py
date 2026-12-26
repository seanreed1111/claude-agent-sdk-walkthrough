"""The specialists' look-up tools, served by an in-process MCP server."""

from __future__ import annotations

import json
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, ToolAnnotations, create_sdk_mcp_server, tool
from pydantic import ValidationError

from dep_doctor.contracts import Upgrade, json_schema
from dep_doctor.evidence import explain
from dep_doctor.sources import (
    SourceError,
    SourceNotFound,
    Sources,
    SourceTooLarge,
    SourceUnavailable,
)
from dep_doctor.specialists import SOURCES_KEY

# The first word of a tool error is the word a specialist uses in its own failure report.
ERROR_KINDS: dict[type[SourceError], str] = {
    SourceUnavailable: "source_unavailable",
    SourceNotFound: "source_not_found",
    SourceTooLarge: "source_too_large",
}


def text_result(text: str, *, is_error: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
    if is_error:
        result["is_error"] = True
    return result


def make_sources_server(sources: Sources) -> McpSdkServerConfig:
    """Both tools take an ``Upgrade``: the fields every task has."""

    async def answer(args: dict[str, Any], what: str) -> dict[str, Any]:
        try:
            query = Upgrade.model_validate(args)
        except ValidationError as exc:
            return text_result(explain(exc), is_error=True)
        try:
            if what == "advisories":
                found = await sources.advisories(query.package, query.pinned)
                return text_result(json.dumps(found))
            return text_result(
                await sources.changes_between(query.package, query.pinned, query.target)
            )
        except SourceError as exc:
            return text_result(f"{ERROR_KINDS[type(exc)]}: {exc}", is_error=True)

    @tool(
        "advisories",
        "Published vulnerabilities in the pinned version of a package, as JSON.",
        json_schema(Upgrade),
        annotations=ToolAnnotations(readOnlyHint=True),
    )
    async def advisories(args: dict[str, Any]) -> dict[str, Any]:
        return await answer(args, "advisories")

    @tool(
        "changelog",
        "The package's own changelog entries after the pinned version, up to the target.",
        json_schema(Upgrade),
        annotations=ToolAnnotations(readOnlyHint=True),
    )
    async def changelog(args: dict[str, Any]) -> dict[str, Any]:
        return await answer(args, "changelog")

    return create_sdk_mcp_server(name=SOURCES_KEY, version="1.0.0", tools=[advisories, changelog])

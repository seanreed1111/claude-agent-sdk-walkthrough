"""The OSV MCP server, in-process, through a real MCP client."""

from __future__ import annotations

import pytest
from mcp import Client

from osv_mcp.server import build_server
from tests.fakes import FakeVulnDB

pytestmark = pytest.mark.anyio


async def test_tool_schema_comes_from_the_signature() -> None:
    async with Client(build_server(FakeVulnDB())) as client:
        (tool,) = (await client.list_tools()).tools
    assert tool.name == "query_vulnerabilities"
    assert set(tool.input_schema["required"]) == {"package", "version"}


async def test_returns_structured_advisories() -> None:
    async with Client(build_server(FakeVulnDB())) as client:
        result = await client.call_tool(
            "query_vulnerabilities", {"package": "requests", "version": "2.25.0"}
        )
    assert not result.is_error
    assert result.structured_content == {
        "result": [{"id": "GHSA-j8r2-6x86-q33q", "summary": "", "aliases": ["CVE-2023-32681"]}]
    }


@pytest.mark.parametrize(
    "arguments",
    [
        {"package": " ", "version": "1.0"},
        {"package": "requests", "version": ""},
        {"package": "requests; drop table", "version": "1.0"},
        {"package": "requests"},
    ],
)
async def test_invalid_arguments_are_error_results(arguments: dict[str, str]) -> None:
    async with Client(build_server(FakeVulnDB())) as client:
        result = await client.call_tool("query_vulnerabilities", arguments)
    assert result.is_error


async def test_schema_carries_the_constraints() -> None:
    async with Client(build_server(FakeVulnDB())) as client:
        (tool,) = (await client.list_tools()).tools
    assert "pattern" in tool.input_schema["properties"]["package"]

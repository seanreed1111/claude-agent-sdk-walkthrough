"""The in-process MCP server, exercised through a real MCP client (no network)."""

from __future__ import annotations

import pytest
from mcp import Client

from dep_doctor.models import PackageQuery
from dep_doctor.pypi import PackageIndexError
from dep_doctor.tools import PACKAGE_SCHEMA, PYPI_TOOL, make_deps_server
from tests.fakes import FakeIndex

pytestmark = pytest.mark.anyio


def _text(result) -> str:
    return "".join(block.text for block in result.content)


async def test_tool_is_listed_with_its_schema() -> None:
    async with Client(make_deps_server(FakeIndex())["instance"]) as client:
        tools = (await client.list_tools()).tools
    assert [t.name for t in tools] == ["pypi_latest_version"]
    assert tools[0].input_schema == PACKAGE_SCHEMA
    assert PackageQuery.model_json_schema() == PACKAGE_SCHEMA
    assert PACKAGE_SCHEMA["properties"]["name"]["pattern"]  # the model's rule reached the schema
    assert PYPI_TOOL == "mcp__deps__pypi_latest_version"


async def test_known_package() -> None:
    async with Client(make_deps_server(FakeIndex())["instance"]) as client:
        result = await client.call_tool("pypi_latest_version", {"name": "requests"})
    assert not result.is_error
    assert _text(result) == "requests 2.33.1"


async def test_unknown_package_is_an_error_result() -> None:
    async with Client(make_deps_server(FakeIndex())["instance"]) as client:
        result = await client.call_tool("pypi_latest_version", {"name": "nope"})
    assert result.is_error
    assert "not found" in _text(result)


async def test_index_failure_is_an_error_result() -> None:
    class BrokenIndex:
        async def latest_version(self, name: str) -> str:
            raise PackageIndexError("PyPI answered HTTP 503")

    async with Client(make_deps_server(BrokenIndex())["instance"]) as client:
        result = await client.call_tool("pypi_latest_version", {"name": "requests"})
    assert result.is_error
    assert "HTTP 503" in _text(result)


async def test_missing_argument_is_rejected_before_the_handler() -> None:
    async with Client(make_deps_server(FakeIndex())["instance"]) as client:
        result = await client.call_tool("pypi_latest_version", {})
    assert result.is_error


@pytest.mark.parametrize("bad", ["", "requests; rm -rf /", "-leading-dash", "x" * 101])
async def test_invalid_names_never_reach_the_index(bad: str) -> None:
    index = FakeIndex()
    calls: list[str] = []
    original = index.latest_version

    async def spy(name: str) -> str:
        calls.append(name)
        return await original(name)

    index.latest_version = spy  # type: ignore[method-assign]
    async with Client(make_deps_server(index)["instance"]) as client:
        result = await client.call_tool("pypi_latest_version", {"name": bad})
    assert result.is_error
    assert calls == []

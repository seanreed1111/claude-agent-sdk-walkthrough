from __future__ import annotations

from typing import Any

import pytest
from claude_agent_sdk import SdkMcpTool

import dep_doctor.tools
from dep_doctor.osv import VulnerabilityDBError
from dep_doctor.pypi import PackageIndexError
from tests.fakes import FakeAdvisories, FakeIndex

pytestmark = pytest.mark.anyio


class Down:
    async def latest_version(self, name: str) -> str:
        raise PackageIndexError("PyPI answered HTTP 503")

    async def query(self, package: str, version: str) -> list[Any]:
        raise VulnerabilityDBError("OSV answered HTTP 500")


@pytest.fixture
def made(monkeypatch: pytest.MonkeyPatch) -> list[SdkMcpTool[Any]]:
    made: list[SdkMcpTool[Any]] = []
    monkeypatch.setattr(
        dep_doctor.tools, "create_sdk_mcp_server", lambda name, version, tools: made.extend(tools)
    )
    return made


async def test_answers(made: list[SdkMcpTool[Any]]) -> None:
    dep_doctor.tools.make_deps_server(FakeIndex(), FakeAdvisories())
    pypi, osv = made
    assert (await pypi.handler({"name": "requests"}))["content"][0]["text"] == "requests 2.34.2"
    assert (await pypi.handler({"name": "nope"}))["is_error"]
    found = await osv.handler({"package": "requests", "version": "2.25.0"})
    assert "GHSA-j8r2-6x86-q33q" in found["content"][0]["text"]


async def test_a_source_that_is_down_is_an_error_the_agent_can_read(
    made: list[SdkMcpTool[Any]],
) -> None:
    dep_doctor.tools.make_deps_server(Down(), Down())
    pypi, osv = made
    for reply in (
        await pypi.handler({"name": "requests"}),
        await osv.handler({"package": "requests", "version": "1"}),
    ):
        assert reply["is_error"] and "Could not look up requests" in reply["content"][0]["text"]

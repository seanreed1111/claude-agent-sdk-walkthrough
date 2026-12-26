"""The agent's two look-ups, served by one in-process MCP server.

Post 1 ran the advisory look-up as a separate MCP server over stdio. The CLI starts such a
server for every run, so here that would be one more process per message.
"""

from __future__ import annotations

import json
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, ToolAnnotations, create_sdk_mcp_server, tool

from dep_doctor.models import PackageQuery, PinQuery
from dep_doctor.osv import VulnerabilityDB, VulnerabilityDBError
from dep_doctor.pypi import PackageIndex, PackageIndexError, PackageNotFound

SERVER_KEY = "deps"
PYPI_TOOL = f"mcp__{SERVER_KEY}__pypi_latest_version"
OSV_TOOL = f"mcp__{SERVER_KEY}__query_vulnerabilities"
READ_ONLY = ToolAnnotations(readOnlyHint=True)


def _text(text: str, *, is_error: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
    if is_error:
        result["is_error"] = True
    return result


def make_deps_server(index: PackageIndex, advisories: VulnerabilityDB) -> McpSdkServerConfig:
    """Build the server for one run. Both sources are shared by all runs."""

    # The SDK checks the arguments against the JSON schema before a tool runs.
    @tool(
        "pypi_latest_version",
        "Return the latest released version of a Python package on PyPI.",
        PackageQuery.model_json_schema(),
        annotations=READ_ONLY,
    )
    async def pypi_latest_version(args: dict[str, Any]) -> dict[str, Any]:
        name = PackageQuery.model_validate(args).name
        try:
            return _text(f"{name} {await index.latest_version(name)}")
        except PackageNotFound:
            return _text(f"{name} was not found on PyPI.", is_error=True)
        except PackageIndexError as exc:
            return _text(f"Could not look up {name}: {exc}", is_error=True)

    @tool(
        "query_vulnerabilities",
        "List published security advisories (OSV.dev) for one PyPI package version.",
        PinQuery.model_json_schema(),
        annotations=READ_ONLY,
    )
    async def query_vulnerabilities(args: dict[str, Any]) -> dict[str, Any]:
        pin = PinQuery.model_validate(args)
        try:
            found = await advisories.query(pin.package, pin.version)
        except VulnerabilityDBError as exc:
            return _text(f"Could not look up {pin.package}: {exc}", is_error=True)
        return _text(json.dumps([advisory.model_dump() for advisory in found]))

    return create_sdk_mcp_server(
        name=SERVER_KEY, version="1.0.0", tools=[pypi_latest_version, query_vulnerabilities]
    )

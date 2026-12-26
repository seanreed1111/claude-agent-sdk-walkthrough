"""Custom tools, served to the agent as an in-process MCP server.

``@tool`` turns an async function into an MCP tool, and ``create_sdk_mcp_server``
bundles tools into a server that runs inside this Python process: no subprocess,
no network hop. The agent sees each tool as ``mcp__<server key>__<tool name>``.
"""

from __future__ import annotations

import sys
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, ToolAnnotations, create_sdk_mcp_server, tool
from claude_agent_sdk.types import McpHttpServerConfig, McpStdioServerConfig
from pydantic import ValidationError

from dep_doctor.checks import CheckLog
from dep_doctor.config import Settings
from dep_doctor.models import PackageQuery
from dep_doctor.pypi import PackageIndex, PackageIndexError, PackageNotFound

SERVER_KEY = "deps"
PYPI_TOOL = f"mcp__{SERVER_KEY}__pypi_latest_version"

OSV_SERVER_KEY = "osv"
OSV_TOOL = f"mcp__{OSV_SERVER_KEY}__query_vulnerabilities"

CHECKS_SERVER_KEY = "checks"
CHECKS_TOOL = f"mcp__{CHECKS_SERVER_KEY}__last_output"

# Pass the JSON schema dict, never the model class: in claude-agent-sdk 0.2.200 a
# Pydantic class given to @tool becomes an empty schema.
PACKAGE_SCHEMA: dict[str, Any] = PackageQuery.model_json_schema()


def _text(text: str, *, is_error: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
    if is_error:
        result["is_error"] = True
    return result


def make_deps_server(index: PackageIndex) -> McpSdkServerConfig:
    """Build the in-process server. The index is injected, so tests pass a fake."""

    @tool(
        "pypi_latest_version",
        "Return the latest released version of a Python package on PyPI.",
        PACKAGE_SCHEMA,
        annotations=ToolAnnotations(readOnlyHint=True),
    )
    async def pypi_latest_version(args: dict[str, Any]) -> dict[str, Any]:
        # The SDK already checked args against PACKAGE_SCHEMA; this gives typed access
        # and a clear error if the two ever drift apart.
        try:
            query = PackageQuery.model_validate(args)
        except ValidationError as exc:
            return _text(f"Invalid input: {exc.errors()[0]['msg']}", is_error=True)
        name = query.name
        try:
            version = await index.latest_version(name)
        except PackageNotFound:
            # Errors go back to the model as a tool result it can reason about.
            return _text(f"{name} was not found on PyPI.", is_error=True)
        except PackageIndexError as exc:
            return _text(f"Could not look up {name}: {exc}", is_error=True)
        return _text(f"{name} {version}")

    return create_sdk_mcp_server(name=SERVER_KEY, version="1.0.0", tools=[pypi_latest_version])


def make_checks_server(log: CheckLog) -> McpSdkServerConfig:
    """Lets the fixing agent read the newest check's output, as data."""

    @tool(
        "last_output",
        "Return the raw output of the newest check on the project (resolver or tests).",
        {"type": "object", "properties": {}, "additionalProperties": False},
        annotations=ToolAnnotations(readOnlyHint=True),
    )
    async def last_output(args: dict[str, Any]) -> dict[str, Any]:
        return _text(log.output)

    return create_sdk_mcp_server(name=CHECKS_SERVER_KEY, version="1.0.0", tools=[last_output])


def osv_server_config(settings: Settings) -> McpStdioServerConfig | McpHttpServerConfig:
    """How the agent reaches the external OSV MCP server.

    stdio (default): the CLI starts ``python -m osv_mcp`` as its own subprocess. We use
    this interpreter (``sys.executable``), not ``uv run osv-mcp``: the agent's cwd is
    the audited project, where ``uv run`` would pick up that project's pyproject.toml.

    HTTP: you start ``uv run osv-mcp --http`` yourself, and the CLI connects to it.
    """
    if settings.osv_uses_http:
        return {"type": "http", "url": settings.osv_http_url}
    return {"type": "stdio", "command": sys.executable, "args": ["-m", "osv_mcp"]}

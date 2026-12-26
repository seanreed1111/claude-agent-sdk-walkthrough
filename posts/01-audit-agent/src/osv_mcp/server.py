"""The MCP server: one tool, ``query_vulnerabilities``.

Built with the official ``mcp`` package (``MCPServer``, called FastMCP before mcp 2.0).
It knows nothing about the Claude Agent SDK: any MCP client can use it.
"""

from __future__ import annotations

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from osv_mcp.osv import Advisory, OsvDB, VulnerabilityDB

# Same rule as dep_doctor.models; duplicated so this server stands alone.
PACKAGE_NAME_PATTERN = r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$"


def build_server(db: VulnerabilityDB | None = None) -> MCPServer:
    """Build the server around a vulnerability database (OSV.dev by default)."""
    database: VulnerabilityDB = db if db is not None else OsvDB()
    server = MCPServer("osv", instructions="Look up published advisories for PyPI packages.")

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
    async def query_vulnerabilities(
        package: Annotated[str, Field(pattern=PACKAGE_NAME_PATTERN, max_length=100)],
        version: Annotated[str, Field(pattern=r"^[A-Za-z0-9.+!_-]+$", max_length=64)],
    ) -> list[Advisory]:
        """List published security advisories (OSV.dev) for one PyPI package version."""
        # MCPServer turns the Annotated constraints into the tool's JSON schema and
        # validates arguments with Pydantic before this function runs.
        return await database.query(package, version)

    return server

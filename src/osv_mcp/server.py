"""The MCP server: one tool, ``query_vulnerabilities``.

Built with the official ``mcp`` package (``MCPServer``, called FastMCP before mcp 2.0).
It knows nothing about the Claude Agent SDK: any MCP client can use it.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from osv_mcp.osv import Advisory, OsvDB, VulnerabilityDB


def build_server(db: VulnerabilityDB | None = None) -> MCPServer:
    """Build the server around a vulnerability database (OSV.dev by default)."""
    database: VulnerabilityDB = db if db is not None else OsvDB()
    server = MCPServer("osv", instructions="Look up published advisories for PyPI packages.")

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
    async def query_vulnerabilities(package: str, version: str) -> list[Advisory]:
        """List published security advisories (OSV.dev) for one PyPI package version."""
        if not package.strip() or not version.strip():
            raise ValueError("package and version must not be empty")
        return await database.query(package, version)

    return server

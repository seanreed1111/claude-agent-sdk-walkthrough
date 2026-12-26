"""Starts the real osv-mcp server as a subprocess over stdio and over HTTP.

No OSV.dev calls: these tests only list the server's tools.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from collections.abc import Iterator

import pytest
from mcp import Client, StdioServerParameters

pytestmark = pytest.mark.anyio


async def test_stdio() -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "osv_mcp"])
    async with Client(params) as client:
        tools = (await client.list_tools()).tools
    assert [t.name for t in tools] == ["query_vulnerabilities"]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def http_server() -> Iterator[str]:
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "osv_mcp", "--http", "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        else:
            pytest.fail("osv-mcp --http did not start")
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


async def test_streamable_http(http_server: str) -> None:
    async with Client(http_server) as client:
        tools = (await client.list_tools()).tools
    assert [t.name for t in tools] == ["query_vulnerabilities"]

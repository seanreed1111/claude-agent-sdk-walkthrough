from __future__ import annotations

import httpx2
import pytest

from dep_doctor.pypi import PackageIndexError, PackageNotFound, PyPIIndex

pytestmark = pytest.mark.anyio


def _client(handler) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=httpx2.MockTransport(handler))


async def test_latest_version_reads_info_version() -> None:
    seen: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(str(request.url))
        return httpx2.Response(200, json={"info": {"version": "2.33.1"}})

    async with _client(handler) as client:
        assert await PyPIIndex(client).latest_version("requests") == "2.33.1"
    assert seen == ["https://pypi.org/pypi/requests/json"]


async def test_404_is_package_not_found() -> None:
    async with _client(lambda request: httpx2.Response(404)) as client:
        with pytest.raises(PackageNotFound):
            await PyPIIndex(client).latest_version("no-such-package")


async def test_server_error_is_index_error() -> None:
    async with _client(lambda request: httpx2.Response(503)) as client:
        with pytest.raises(PackageIndexError, match="HTTP 503"):
            await PyPIIndex(client).latest_version("requests")


async def test_network_error_is_index_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no route", request=request)

    async with _client(handler) as client:
        with pytest.raises(PackageIndexError, match="could not reach PyPI"):
            await PyPIIndex(client).latest_version("requests")

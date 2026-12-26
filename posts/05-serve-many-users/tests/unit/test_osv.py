from __future__ import annotations

import json

import httpx2
import pytest

from dep_doctor.osv import Advisory, OsvDB, VulnerabilityDBError

pytestmark = pytest.mark.anyio

OSV_REPLY = {
    "vulns": [
        {
            "id": "GHSA-j8r2-6x86-q33q",
            "summary": "Unintended leak of Proxy-Authorization header",
            "aliases": ["CVE-2023-32681"],
        },
        {"id": "PYSEC-2021-59"},
    ]
}


async def test_query_posts_package_and_version() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert str(request.url) == "https://api.osv.dev/v1/query"
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=OSV_REPLY)

    advisories = await OsvDB(httpx2.MockTransport(handler)).query("requests", "2.25.0")
    assert seen == [{"package": {"name": "requests", "ecosystem": "PyPI"}, "version": "2.25.0"}]
    assert advisories == [
        Advisory(
            id="GHSA-j8r2-6x86-q33q",
            summary="Unintended leak of Proxy-Authorization header",
            aliases=["CVE-2023-32681"],
        ),
        Advisory(id="PYSEC-2021-59"),
    ]


async def test_no_vulns_is_an_empty_list() -> None:
    db = OsvDB(httpx2.MockTransport(lambda request: httpx2.Response(200, json={})))
    assert await db.query("requests", "2.33.1") == []


async def test_http_error() -> None:
    db = OsvDB(httpx2.MockTransport(lambda request: httpx2.Response(500)))
    with pytest.raises(VulnerabilityDBError, match="HTTP 500"):
        await db.query("requests", "2.25.0")

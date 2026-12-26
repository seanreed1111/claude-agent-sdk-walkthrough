"""Queries the free OSV.dev API (no key) for advisories on one package version."""

from __future__ import annotations

from typing import Protocol

import httpx2
from pydantic import BaseModel, Field

OSV_QUERY_URL = "https://api.osv.dev/v1/query"


class Advisory(BaseModel):
    """One published vulnerability affecting a package version."""

    id: str = Field(description="OSV id, for example GHSA-xxxx or PYSEC-2023-74")
    summary: str = Field(default="", description="One-line description, if OSV has one")
    aliases: list[str] = Field(default_factory=list, description="Other ids, such as CVEs")


class VulnerabilityDBError(Exception):
    """The vulnerability database could not answer."""


class VulnerabilityDB(Protocol):
    """Anything that can list advisories for a package version."""

    async def query(self, package: str, version: str) -> list[Advisory]: ...


class OsvDB:
    """``VulnerabilityDB`` backed by api.osv.dev.

    ``transport`` exists for tests: pass ``httpx2.MockTransport`` to avoid the network.
    """

    def __init__(self, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def query(self, package: str, version: str) -> list[Advisory]:
        body = {"package": {"name": package, "ecosystem": "PyPI"}, "version": version}
        try:
            async with httpx2.AsyncClient(transport=self._transport, timeout=10.0) as client:
                response = await client.post(OSV_QUERY_URL, json=body)
        except httpx2.HTTPError as exc:
            raise VulnerabilityDBError(f"could not reach OSV: {exc}") from exc
        if response.status_code != 200:
            raise VulnerabilityDBError(f"OSV answered HTTP {response.status_code}")
        vulns = response.json().get("vulns", [])
        return [
            Advisory(id=v["id"], summary=v.get("summary", ""), aliases=v.get("aliases", []))
            for v in vulns
        ]

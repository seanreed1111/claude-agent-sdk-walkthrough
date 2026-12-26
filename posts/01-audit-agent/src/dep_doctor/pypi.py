"""Looks up the latest release of a package on PyPI."""

from __future__ import annotations

from typing import Protocol

import httpx2

PYPI_URL = "https://pypi.org/pypi/{name}/json"


class PackageIndexError(Exception):
    """The index could not answer."""


class PackageNotFound(PackageIndexError):
    """No such package on the index."""


class PackageIndex(Protocol):
    """Anything that can tell us a package's latest version."""

    async def latest_version(self, name: str) -> str: ...


class PyPIIndex:
    """``PackageIndex`` backed by PyPI's JSON API, sharing one async HTTP client."""

    def __init__(self, client: httpx2.AsyncClient) -> None:
        self._client = client

    async def latest_version(self, name: str) -> str:
        try:
            response = await self._client.get(PYPI_URL.format(name=name))
        except httpx2.HTTPError as exc:
            raise PackageIndexError(f"could not reach PyPI: {exc}") from exc
        if response.status_code == 404:
            raise PackageNotFound(f"{name} is not on PyPI")
        if response.status_code != 200:
            raise PackageIndexError(f"PyPI answered HTTP {response.status_code} for {name}")
        version = response.json()["info"]["version"]
        return str(version)

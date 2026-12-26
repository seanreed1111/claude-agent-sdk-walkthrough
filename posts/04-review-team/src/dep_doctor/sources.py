"""Where the specialists' facts come from: PyPI and GitHub, both free and without a key.

Each source sits behind a small Protocol, so tests pass fakes and never touch the network.
Every failure is one of three exceptions. The names matter: a specialist passes them on as
the kind of its own failure report (``contracts.Failed``).
"""

from __future__ import annotations

import re
from contextlib import suppress
from typing import Any, Protocol

import httpx2
from packaging.version import InvalidVersion, Version

PYPI_URL = "https://pypi.org/pypi/{path}/json"
RAW_URL = "https://raw.githubusercontent.com/{repo}/HEAD/{name}"
CHANGELOG_NAMES = ("CHANGES.rst", "CHANGELOG.md", "HISTORY.md", "CHANGES.md", "CHANGELOG.rst")
MAX_CHANGELOG_CHARS = 80_000

_GITHUB_REPO = re.compile(r"^https?://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?(?:[/#?].*)?$")
# "3.1.0", "Version 3.1.0", "## [v3.1.0] - 2026-01-01", "3.1.0 (2026-01-01)", but no prose.
_HEADING = re.compile(
    r"^(?:#+\s*)?(?:Version\s+)?\[?v?(\d+(?:\.\d+)+\w*)\]?(?:\(\S*\))?\s*(?:[-\u2013(:].*)?$"
)


class SourceError(Exception):
    """A source could not answer."""


class SourceUnavailable(SourceError):
    """It may answer later: a timeout, or an error on the server's side."""


class SourceNotFound(SourceError):
    """It has nothing on this package, and asking again won't change that."""


class SourceTooLarge(SourceError):
    """The answer is longer than an agent should read."""


class PackageIndex(Protocol):
    """Knows the newest release of a package."""

    async def latest_version(self, name: str) -> str: ...


class AdvisorySource(Protocol):
    """Knows the published advisories for one package version."""

    async def advisories(self, name: str, version: str) -> list[dict[str, Any]]: ...


class ChangelogSource(Protocol):
    """Knows what changed after one version, up to and including another."""

    async def changes_between(self, name: str, pinned: str, target: str) -> str: ...


class Sources(PackageIndex, AdvisorySource, ChangelogSource, Protocol):
    """Everything the review needs to look up."""


def cut_changelog(text: str, pinned: str, target: str) -> str:
    """The sections of a changelog for versions in ``(pinned, target]``.

    Empty if there is no section for the target itself: a changelog that stops earlier would
    look like a release without breaking changes.
    """
    low, high = Version(pinned), Version(target)
    kept: list[str] = []
    keeping = has_target = False
    for line in text.splitlines():
        match = _HEADING.match(line)
        if match:
            with suppress(InvalidVersion):  # not a version after all: same section as before
                keeping = low < Version(match[1]) <= high
                has_target = has_target or Version(match[1]) == high
        if keeping:
            kept.append(line)
    return "\n".join(kept).strip() if has_target else ""


class WebSources:
    """``Sources`` backed by PyPI's JSON API and the changelog file on GitHub."""

    def __init__(self, client: httpx2.AsyncClient) -> None:
        self._client = client

    async def _get(self, url: str) -> httpx2.Response | None:
        """The response, or ``None`` for a 404."""
        try:
            response = await self._client.get(url)
        except httpx2.HTTPError as exc:
            raise SourceUnavailable(f"could not reach {httpx2.URL(url).host}") from exc
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise SourceUnavailable(f"{httpx2.URL(url).host} answered HTTP {response.status_code}")
        return response

    async def _pypi(self, path: str) -> dict[str, Any]:
        response = await self._get(PYPI_URL.format(path=path))
        if response is None:
            raise SourceNotFound(f"{path} is not on PyPI")
        body: dict[str, Any] = response.json()
        return body

    async def latest_version(self, name: str) -> str:
        return str((await self._pypi(name))["info"]["version"])

    async def advisories(self, name: str, version: str) -> list[dict[str, Any]]:
        found = (await self._pypi(f"{name}/{version}")).get("vulnerabilities") or []
        # PyPI lists many advisories twice, under a GHSA id and a PYSEC id.
        known: set[str] = set()
        unique: list[dict[str, Any]] = []
        for entry in found:
            ids = {entry["id"], *entry.get("aliases", [])}
            if entry.get("withdrawn") or known & ids:
                continue
            known |= ids
            fields = ("id", "aliases", "fixed_in", "details")
            unique.append({field: entry.get(field) for field in fields})
        return unique

    async def changes_between(self, name: str, pinned: str, target: str) -> str:
        links = (await self._pypi(name))["info"].get("project_urls") or {}
        repos = [match[1] for url in links.values() if (match := _GITHUB_REPO.match(url))]
        repo = next((r for r in repos if not r.startswith("sponsors/")), None)
        if repo is None:
            raise SourceNotFound(f"PyPI has no GitHub link for {name}")
        for file_name in CHANGELOG_NAMES:
            response = await self._get(RAW_URL.format(repo=repo, name=file_name))
            if response is None:
                continue
            text = cut_changelog(response.text, pinned, target)
            if not text:
                break  # a changelog, but not one we can cut by version
            if len(text) > MAX_CHANGELOG_CHARS:
                raise SourceTooLarge(f"{len(text)} characters of changes for {name}")
            return text
        raise SourceNotFound(f"no changelog of {name} with a section for {target}")

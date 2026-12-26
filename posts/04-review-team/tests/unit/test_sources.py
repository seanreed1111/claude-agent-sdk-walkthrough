from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from dep_doctor.pins import PinsUnreadable, find_upgrades, read_pins
from dep_doctor.sources import (
    SourceNotFound,
    SourceTooLarge,
    SourceUnavailable,
    WebSources,
    cut_changelog,
)
from tests.fakes import FakeSources

pytestmark = pytest.mark.anyio
RST = "Version 3.1.6\n---\nnew\n\nVersion 3.0.3\n---\nold\n"
MD = "# History\n\ndev\n---\n\n## [v2.1.0] - 2026\n- b\n\n2.0.0 (2025)\n---\n- a\n1.9\n---\n- z\n"


def sources(answer: Callable[[str], Any]) -> WebSources:
    def handler(request: httpx2.Request) -> httpx2.Response:
        found = answer(str(request.url))
        if isinstance(found, int):
            return httpx2.Response(found)
        if isinstance(found, str):
            return httpx2.Response(200, text=found)
        return httpx2.Response(200, json=found)

    return WebSources(httpx2.AsyncClient(transport=httpx2.MockTransport(handler)))


def pypi(**links: str) -> dict[str, Any]:
    return {"info": {"version": "3.1.6", "project_urls": links}}


def test_cut_changelog_keeps_only_the_versions_in_between() -> None:
    assert cut_changelog(RST, "3.0.3", "3.1.6") == "Version 3.1.6\n---\nnew"
    assert "- z" not in cut_changelog(MD, "1.9", "2.1.0")
    assert "- a" in cut_changelog(MD, "1.9", "2.1.0") and "- b" in cut_changelog(MD, "1.9", "2.1.0")
    assert cut_changelog("no versions here", "1.0", "2.0") == ""


def test_a_changelog_that_stops_before_the_target_does_not_count() -> None:
    assert cut_changelog(RST, "3.0.3", "3.1.7") == ""


def test_a_sentence_that_starts_with_a_version_is_not_a_heading() -> None:
    text = "3.0.0 (2026)\n---\n- kept\n1.0 style calls are gone\n- kept too\n"
    assert cut_changelog(text, "2.0", "3.0.0").endswith("- kept too")


async def test_the_changelog_comes_from_the_projects_repository() -> None:
    def answer(url: str) -> Any:
        if "pypi.org" in url:
            return pypi(Fund="https://github.com/sponsors/x", Source="https://github.com/p/jinja/")
        assert url.startswith("https://raw.githubusercontent.com/p/jinja/HEAD/")
        return RST if url.endswith("CHANGELOG.md") else 404

    assert "new" in await sources(answer).changes_between("jinja2", "3.0.3", "3.1.6")


async def test_each_way_to_fail_has_its_own_exception() -> None:
    link = pypi(Source="https://github.com/p/x")
    cases: list[tuple[Callable[[str], Any], type[Exception]]] = [
        (lambda url: 503, SourceUnavailable),
        (lambda url: 404, SourceNotFound),
        (lambda url: pypi(Home="https://example.com"), SourceNotFound),
        (lambda url: link if "pypi" in url else 404, SourceNotFound),
        (lambda url: link if "pypi" in url else "no versions", SourceNotFound),
        (lambda url: link if "pypi" in url else "3.1.6\n" + "x" * 90_000, SourceTooLarge),
    ]
    for answer, error in cases:
        with pytest.raises(error):
            await sources(answer).changes_between("x", "3.0.3", "3.1.6")


async def test_a_network_error_is_unavailable() -> None:
    def broken(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectTimeout("slow")

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(broken))
    with pytest.raises(SourceUnavailable, match=r"could not reach pypi\.org"):
        await WebSources(client).latest_version("x")


async def test_advisories_are_listed_once_and_without_withdrawn_ones() -> None:
    def entry(id_: str, *aliases: str, withdrawn: str | None = None) -> dict[str, Any]:
        return {"id": id_, "aliases": list(aliases), "withdrawn": withdrawn, "details": "d"}

    body = {
        "vulnerabilities": [
            entry("GHSA-1", "CVE-1", "PYSEC-1"),
            entry("PYSEC-1", "CVE-1", "GHSA-1"),
            entry("GHSA-2", withdrawn="2026-01-01"),
        ]
    }
    found = await sources(lambda url: body).advisories("x", "1.0")
    assert [advisory["id"] for advisory in found] == ["GHSA-1"]


def test_pins_are_written_the_normal_way() -> None:
    text = '[project]\ndependencies = ["jinja2==v3.0.3"]\n'
    assert read_pins(text) == {"jinja2": "3.0.3"}


def test_read_pins() -> None:
    text = '[project]\ndependencies = ["Jinja2==3.0.3", "a>=1", "b==1.*", "c[x]==2.0; os_name"]\n'
    with pytest.raises(PinsUnreadable):
        read_pins(text)
    assert read_pins(text.replace("; os_name", "")) == {"jinja2": "3.0.3", "c": "2.0"}
    with pytest.raises(PinsUnreadable):
        read_pins("not toml [")


async def test_find_upgrades_skips_current_and_unknown_pins() -> None:
    text = '[project]\ndependencies = ["jinja2==3.0.3", "requests==2.34.2", "private==1.0"]\n'
    upgrades = await find_upgrades(text, FakeSources())
    assert [(u.package, u.target) for u in upgrades] == [("jinja2", "3.1.6")]

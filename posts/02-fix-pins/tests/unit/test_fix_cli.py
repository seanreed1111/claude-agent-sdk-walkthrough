from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest

from dep_doctor.cli import _parser, run_fix
from dep_doctor.keys import StaticKeyProvider
from tests.fakes import FAKE_KEY, FakeChecks, FakeIndex, make_settings

EXAMPLES = Path(__file__).parents[2] / "examples"
PROJECT = EXAMPLES / "order-emails"
REPORT = EXAMPLES / "order-emails-report.json"
LATEST = {"requests": "2.34.2", "urllib3": "2.8.1", "jinja2": "3.1.6"}
pytestmark = pytest.mark.anyio


def never_connect(options: Any) -> Any:
    raise AssertionError("no agent should start")


async def fix_command(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    code = await run_fix(
        _parser().parse_args(["fix", *argv]),
        make_settings(),
        StaticKeyProvider(FAKE_KEY),
        FakeIndex(LATEST),
        FakeChecks(),
        never_connect,
        out,
    )
    return code, out.getvalue()


async def test_dry_run_prints_the_plan_and_starts_nothing() -> None:
    code, output = await fix_command(str(PROJECT), "--report", str(REPORT), "--dry-run")
    assert code == 0
    assert output.splitlines() == [
        "Upgrade plan",
        "  urllib3        1.26.18 -> up to 2.8.1  (high)",
        "  requests       2.31.0 -> up to 2.34.2  (medium)",
        "  jinja2         3.0.3 -> up to 3.1.6  (medium)",
    ]


async def test_a_report_with_nothing_to_upgrade_starts_nothing(tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"project": "p", "summary": "s", "findings": []}))
    code, output = await fix_command(str(PROJECT), "--report", str(report))
    assert code == 0 and "nothing to upgrade" in output


@pytest.mark.parametrize("content", [None, "not json", '{"project": "p"}', "\udcff"])
async def test_a_bad_report_is_a_clear_error(tmp_path: Path, content: str | None) -> None:
    report = tmp_path / "report.json"
    if content is not None:
        report.write_text(content, errors="surrogateescape")
    with pytest.raises(SystemExit, match="can't use the report"):
        await fix_command(str(PROJECT), "--report", str(report))


@pytest.mark.parametrize("content", [b"[project", b"\xff\xfe"])
async def test_an_unreadable_pyproject_is_a_clear_error(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "pyproject.toml").write_bytes(content)
    with pytest.raises(SystemExit, match=r"can't read pyproject\.toml"):
        await fix_command(str(tmp_path), "--report", str(REPORT))


async def test_fixing_needs_explicit_trust_in_the_projects_code() -> None:
    with pytest.raises(SystemExit, match="--trust-project-code"):
        await fix_command(str(PROJECT), "--report", str(REPORT))


async def test_a_symlinked_pyproject_is_refused(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").symlink_to(PROJECT / "pyproject.toml")
    with pytest.raises(SystemExit, match="symlink"):
        await fix_command(str(tmp_path), "--report", str(REPORT))

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from dep_doctor.cli import _parser, main, run_audit
from dep_doctor.keys import StaticKeyProvider
from tests.fakes import (
    FAKE_KEY,
    SAMPLE_REPORT,
    FakeIndex,
    FakeRunner,
    make_settings,
    result_message,
    text_message,
)

SAMPLE = Path(__file__).parents[2] / "examples" / "sample-project"
pytestmark = pytest.mark.anyio


async def test_audit_lets_the_agent_read_the_project() -> None:
    args = _parser().parse_args(["audit", str(SAMPLE)])
    runner = FakeRunner([text_message("done"), result_message(structured_output=SAMPLE_REPORT)])
    code = await run_audit(
        args, make_settings(), StaticKeyProvider(FAKE_KEY), FakeIndex(), runner, io.StringIO()
    )
    assert code == 0
    prompt, options = runner.calls[0]
    assert "requests==2.25.0" not in prompt  # the agent reads the file itself now
    assert options.cwd == SAMPLE.resolve()


async def test_print_options_needs_no_runner_call() -> None:
    args = _parser().parse_args(["audit", str(SAMPLE), "--print-options"])
    runner = FakeRunner([])
    out = io.StringIO()
    code = await run_audit(
        args, make_settings(), StaticKeyProvider(FAKE_KEY), FakeIndex(), runner, out
    )
    assert code == 0 and runner.calls == []
    assert json.loads(out.getvalue())["tools"] == ["Read", "Glob"]


async def test_failed_audit_exits_1() -> None:
    args = _parser().parse_args(["audit", str(SAMPLE)])
    runner = FakeRunner([result_message("error_max_turns", is_error=True)])
    code = await run_audit(
        args, make_settings(), StaticKeyProvider(FAKE_KEY), FakeIndex(), runner, io.StringIO()
    )
    assert code == 1


async def test_missing_pyproject_is_a_clear_error(tmp_path) -> None:
    args = _parser().parse_args(["audit", str(tmp_path)])
    with pytest.raises(SystemExit, match=r"no pyproject\.toml"):
        await run_audit(
            args,
            make_settings(),
            StaticKeyProvider(FAKE_KEY),
            FakeIndex(),
            FakeRunner([]),
            io.StringIO(),
        )


def test_help_works() -> None:
    with pytest.raises(SystemExit) as info:
        main(["--help"])
    assert info.value.code == 0


async def test_report_is_printed_and_written_as_json(tmp_path) -> None:
    target = tmp_path / "report.json"
    args = _parser().parse_args(["audit", str(SAMPLE), "--json", str(target)])
    runner = FakeRunner([result_message(structured_output=SAMPLE_REPORT)])
    out = io.StringIO()
    code = await run_audit(
        args, make_settings(), StaticKeyProvider(FAKE_KEY), FakeIndex(), runner, out
    )
    assert code == 0
    table = out.getvalue()
    assert "Audit of sample-project" in table
    assert "requests       2.25.0     2.33.1     medium    GHSA-j8r2-6x86-q33q" in table
    assert "pyyaml         5.3.1      ?          none      -" in table
    assert json.loads(target.read_text()) == SAMPLE_REPORT


async def test_missing_structured_output_exits_1() -> None:
    args = _parser().parse_args(["audit", str(SAMPLE)])
    runner = FakeRunner([result_message()])
    code = await run_audit(
        args, make_settings(), StaticKeyProvider(FAKE_KEY), FakeIndex(), runner, io.StringIO()
    )
    assert code == 1

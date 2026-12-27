"""``dep-doctor runs``: show, check and replay a stored run, as a person would."""

from __future__ import annotations

import pytest

from dep_doctor.cli import _parser, run_action
from runlog.events import ToolFinished
from runlog.store import FolderRunLog
from tests.fakes import make_settings
from tests.harness import FixHarness
from tests.recordings import record

pytestmark = pytest.mark.anyio


async def test_show_check_and_replay(harness: FixHarness) -> None:
    _, log = await record(harness, "stale-tests")
    settings = make_settings(runs_dir=harness.runs)

    async def run(*argv: str) -> tuple[int, str]:
        lines: list[str] = []
        name = log.folder.name[:8]
        code = await run_action(
            _parser().parse_args(["runs", argv[0], name, *argv[1:]]), settings, lines.append
        )
        return code, "\n".join(lines)

    code, text = await run("show")
    assert code == 0 and "!! STALE_CHECK (FM-3.3)" in text and "files are now" in text
    code, text = await run("check")
    assert code == 1 and text.startswith("STALE_CHECK: ")
    code, text = await run("replay")
    assert code == 0 and "5 of 5 recorded answers were played." in text and "No difference." in text
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY"):
        await run("fork", "--at", "0:2")


async def test_files_of_any_step_and_a_copy_to_keep(harness: FixHarness) -> None:
    _, log = await record(harness, "stale-tests")
    settings = make_settings(runs_dir=harness.runs)
    edits = [e for e in log.events() if isinstance(e, ToolFinished) and e.files]
    into, name = harness.folder / "files", log.folder.name

    async def run(*argv: str) -> int:
        return await run_action(_parser().parse_args(["runs", *argv]), settings, print)

    assert await run("files", name, "--at", str(edits[0].seq), "--into", str(into)) == 0
    pins = (into / "pyproject.toml").read_text()
    assert "requests==2.34.2" in pins and "jinja2==3.0.3" in pins  # after the first edit only
    with pytest.raises(SystemExit, match="exists"):
        await run("files", name, "--at", "1", "--into", str(into))

    kept = harness.folder / "kept"
    assert await run("keep", name, "--into", str(kept)) == 0
    assert FolderRunLog(kept).calls() and not (kept / "lock").exists()


async def test_a_name_must_fit_exactly_one_run(harness: FixHarness) -> None:
    settings = make_settings(runs_dir=harness.runs)
    with pytest.raises(SystemExit, match="0 runs"):
        await run_action(_parser().parse_args(["runs", "show", "zz"]), settings, print)

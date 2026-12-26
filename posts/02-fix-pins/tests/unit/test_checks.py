from __future__ import annotations

import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import anyio
import pytest

from dep_doctor.checks import MAX_OUTPUT, CheckResult, SubprocessRunner, UvChecks

pytestmark = pytest.mark.anyio


class RecordingRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], Path, dict[str, str]]] = []

    async def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> CheckResult:
        self.calls.append((list(argv), cwd, dict(env)))
        return CheckResult(True, "")


async def test_resolve_builds_nothing_and_gets_a_clean_environment(tmp_path: Path) -> None:
    runner = RecordingRunner()
    checks = UvChecks(Path("/opt/uv/uv"), tmp_path, runner, {"UV_INDEX_URL": "https://i.example"})
    await checks.resolve(tmp_path)
    [(argv, cwd, env)] = runner.calls
    assert argv[:3] == ["/opt/uv/uv", "pip", "compile"] and "--no-build" in argv
    assert cwd == tmp_path
    assert set(env) == {
        "PATH",
        "HOME",
        "UV_CACHE_DIR",
        "UV_NO_PROGRESS",
        "NO_COLOR",
        "UV_INDEX_URL",
    }
    assert env["HOME"].startswith(str(tmp_path))


async def test_tests_run_on_a_copy_without_secrets(tmp_path: Path) -> None:
    project = tmp_path / "shop"
    (project / ".git").mkdir(parents=True)
    for name in ("pyproject.toml", "app.py", ".env", ".env.local", ".git/config"):
        (project / name).write_text("x")
    (tmp_path / "outside.txt").write_text("x")
    (project / "link").symlink_to(tmp_path / "outside.txt")
    copied: list[str] = []

    class LookingRunner(RecordingRunner):
        async def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> CheckResult:
            copied.extend(_listing(cwd))
            return await super().run(argv, cwd, env)

    runner = LookingRunner()
    await UvChecks(Path("/opt/uv/uv"), tmp_path / "scratch", runner).run_tests(project)
    [(argv, cwd, _)] = runner.calls
    assert argv[-5:] == ["python", "-m", "pytest", "-q", "--tb=short"]
    assert cwd != project and not cwd.exists()  # a copy, and already gone
    assert copied == ["app.py", "link (symlink)", "pyproject.toml"]


def _listing(folder: Path) -> list[str]:
    return sorted(f"{e.name}{' (symlink)' if e.is_symlink() else ''}" for e in os.scandir(folder))


def python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


async def test_output_and_exit_code(tmp_path: Path) -> None:
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    result = await SubprocessRunner(20).run(python(code), tmp_path, {})
    assert not result.ok
    assert set(result.output.split()) == {"out", "err"}


async def test_the_command_sees_only_the_environment_it_is_given(tmp_path: Path) -> None:
    code = "import os; print(sorted(k for k in os.environ if k != 'LC_CTYPE'))"
    result = await SubprocessRunner(20).run(python(code), tmp_path, {"ONLY": "1"})
    assert result == CheckResult(True, "['ONLY']")


async def test_long_output_keeps_the_end(tmp_path: Path) -> None:
    result = await SubprocessRunner(20).run(
        python("print('x' * 100_000); print('the end')"), tmp_path, {}
    )
    assert len(result.output) <= MAX_OUTPUT and result.output.endswith("the end")


LATE = "import time, pathlib; time.sleep(1); pathlib.Path('alive').touch()"


def leaves_a_child(wait: bool) -> list[str]:
    """A command that starts a child which would leave a file behind after a second."""
    start = "run" if wait else "Popen"
    return python(f"import subprocess, sys; subprocess.{start}([sys.executable, '-c', {LATE!r}])")


async def test_a_timeout_stops_the_children_too(tmp_path: Path) -> None:
    result = await SubprocessRunner(0.4).run(leaves_a_child(wait=True), tmp_path, {})
    assert result == CheckResult(False, "stopped after 0.4 seconds")
    await anyio.sleep(1.2)
    assert not (tmp_path / "alive").exists()


async def test_a_finished_command_leaves_no_children_behind(tmp_path: Path) -> None:
    result = await SubprocessRunner(20).run(leaves_a_child(wait=False), tmp_path, {})
    assert result.ok
    await anyio.sleep(1.2)
    assert not (tmp_path / "alive").exists()


async def test_a_cancelled_run_stops_the_command(tmp_path: Path) -> None:
    with anyio.move_on_after(0.4):
        await SubprocessRunner(20).run(leaves_a_child(wait=True), tmp_path, {})
    await anyio.sleep(1.2)
    assert not (tmp_path / "alive").exists()

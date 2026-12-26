"""Checks the program runs on a project: do its pins resolve, and do its tests pass?

They run in a subprocess the agent can't reach. It has no shell, so it can't start one
of these commands, change its arguments or see its environment.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from subprocess import DEVNULL, STDOUT
from typing import IO, Protocol

import anyio

from dep_doctor.permissions import SECRET_PATTERNS

MAX_OUTPUT = 20_000
NOT_COPIED = (*SECRET_PATTERNS, ".git", ".venv", "__pycache__", ".*_cache")


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    output: str


@dataclass
class CheckLog:
    """The newest check's raw output. The agent reads it through a tool, on request."""

    output: str = "No check has run yet."


class ProjectChecks(Protocol):
    """What the hooks need to know about a project."""

    async def resolve(self, project_dir: Path) -> CheckResult:
        """Can the pins be installed together? Runs none of the project's code."""
        ...

    async def run_tests(self, project_dir: Path) -> CheckResult:
        """Do the project's tests pass? Runs its code, and its dependencies' code."""
        ...


class CommandRunner(Protocol):
    """Runs one command and returns its combined output."""

    async def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> CheckResult: ...


@dataclass(frozen=True)
class SubprocessRunner:
    """``CommandRunner`` with a time limit that also covers the command's children."""

    timeout_seconds: float

    async def run(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> CheckResult:
        # Output goes to a file, not a pipe: a leftover child holding a pipe open would
        # keep us waiting after the command itself is done.
        with tempfile.TemporaryFile() as output:
            # start_new_session gives the command its own process group, so we can stop
            # what it started too, not only the first process.
            process = await anyio.open_process(
                list(argv),
                cwd=cwd,
                env=dict(env),
                stdin=DEVNULL,
                stdout=output,
                stderr=STDOUT,
                start_new_session=True,
            )
            try:
                with anyio.fail_after(self.timeout_seconds):
                    code = await process.wait()
            except TimeoutError:
                return CheckResult(False, f"stopped after {self.timeout_seconds:g} seconds")
            finally:  # also after success, and when the run is cancelled
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
            return CheckResult(code == 0, _tail(output))


def _tail(output: IO[bytes]) -> str:
    size = output.seek(0, os.SEEK_END)
    output.seek(max(0, size - MAX_OUTPUT))
    return output.read().decode("utf-8", errors="replace").strip()


@dataclass(frozen=True)
class UvChecks:
    """``ProjectChecks`` run with uv, in an environment we build from nothing."""

    uv: Path
    scratch: Path  # a temp folder that lives as long as this run
    commands: CommandRunner
    extra_env: Mapping[str, str] = field(default_factory=dict)

    def env(self) -> dict[str, str]:
        """Only what uv needs, plus what the user listed. Never the Claude API key."""
        return {
            "PATH": f"{self.uv.parent}:/usr/local/bin:/usr/bin:/bin",
            "HOME": str(self.scratch / "home"),
            "UV_CACHE_DIR": str(self.scratch / "uv-cache"),
            "UV_NO_PROGRESS": "1",
            "NO_COLOR": "1",
            **self.extra_env,
        }

    async def resolve(self, project_dir: Path) -> CheckResult:
        # --no-build: a source distribution can run code while it is being read.
        argv = [str(self.uv), "pip", "compile", "--quiet", "--no-build", "--no-header"]
        argv += ["--python", sys.executable, "pyproject.toml"]
        return await self.commands.run(argv, project_dir, self.env())

    async def run_tests(self, project_dir: Path) -> CheckResult:
        """Run pytest on a throwaway copy, so ordinary tests leave the project alone."""
        self.scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="tests-", dir=self.scratch) as folder:
            copy = Path(folder) / project_dir.name
            ignore = shutil.ignore_patterns(*NOT_COPIED)
            await anyio.to_thread.run_sync(
                lambda: shutil.copytree(project_dir, copy, ignore=ignore, symlinks=True)
            )
            argv = [str(self.uv), "run", "--quiet", "--python", sys.executable]
            argv += ["python", "-m", "pytest", "-q", "--tb=short"]
            return await self.commands.run(argv, copy, self.env())

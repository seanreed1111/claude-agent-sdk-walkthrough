"""The test gate: does this exact ``pyproject.toml`` pass the project's own tests?"""

from __future__ import annotations

import hashlib
from pathlib import Path

from dep_doctor.checks import CheckLog, CheckResult, ProjectChecks


class Gate:
    """Runs the project's tests, at most once for each version of ``pyproject.toml``.

    The hook that keeps the agent working and the program that makes the final decision
    share one gate, so they can't disagree about the same file.
    """

    def __init__(self, project_dir: Path, checks: ProjectChecks, log: CheckLog) -> None:
        self._project_dir = project_dir
        self._checks = checks
        self._log = log
        self._results: dict[str, CheckResult] = {}

    @property
    def runs(self) -> int:
        return len(self._results)

    async def check(self) -> CheckResult:
        """The test result for the file as it is on disk now. Never raises."""
        try:
            result = await self._check()
        except Exception as exc:
            # Not knowing counts as failing. This can't be left to the hook's
            # on_failure option, because Stop hooks ignore it.
            result = CheckResult(False, f"the tests could not be run: {exc}")
        self._log.output = result.output
        return result

    async def _check(self) -> CheckResult:
        digest = self._digest()
        if digest in self._results:
            return self._results[digest]
        result = await self._checks.run_tests(self._project_dir)
        if self._digest() != digest:  # someone saved it meanwhile: what was tested?
            return CheckResult(False, "pyproject.toml changed while the tests ran")
        self._results[digest] = result
        return result

    def _digest(self) -> str:
        return hashlib.sha256((self._project_dir / "pyproject.toml").read_bytes()).hexdigest()

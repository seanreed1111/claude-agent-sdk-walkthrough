"""Plays the checks on every answer. Each answer passes its own step and fails the next one.

Without this, a check that always passes would look like a finished step.
"""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import pytest

from skills_that_load.load import LAST_STEP, answer

ROOT = Path(__file__).parents[1]


def _play_checks(step: int, folder: Path) -> tuple[Path, str]:
    """Checks 1 to ``step + 1`` on one answer, in a pytest of their own."""
    checks = [
        str(path)
        for n in range(1, min(step + 1, LAST_STEP) + 1)
        for path in sorted((ROOT / "tests" / "steps").glob(f"test_step_{n}_*.py"))
    ]
    junit = folder / f"answer-{step}.xml"
    command = [sys.executable, "-m", "pytest", "-q", f"--agent={answer(step)}"]
    command += [f"--junit-xml={junit}", "-p", "no:cacheprovider", *checks]
    run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    return junit, run.stdout + run.stderr


@pytest.fixture(scope="module")
def results(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[dict[int, Future[tuple[Path, str]]]]:
    """All answers, three at a time, because each one plays several whole jobs."""
    folder = tmp_path_factory.mktemp("teeth")
    with ThreadPoolExecutor(max_workers=3) as pool:
        yield {n: pool.submit(_play_checks, n, folder) for n in range(LAST_STEP + 1)}


@pytest.mark.parametrize("step", range(LAST_STEP + 1))
def test_an_answer_passes_its_step_and_fails_the_next(
    step: int, results: dict[int, Future[tuple[Path, str]]]
) -> None:
    junit, output = results[step].result()
    cases = list(ET.parse(junit).getroot().iter("testcase"))
    assert cases, output
    assert not [case for case in cases if case.find("error") is not None], output
    failed = {
        case.attrib["classname"]: failure.attrib["message"]
        for case in cases
        if (failure := case.find("failure")) is not None
    }
    if step == LAST_STEP:
        assert failed == {}
        return
    assert failed and all(f"test_step_{step + 1}_" in name for name in failed), output
    # It fails for the step's own reason, not because something crashed.
    assert all(message.startswith("Failed: ") for message in failed.values()), output
    assert not any("didn't finish" in message for message in failed.values()), output

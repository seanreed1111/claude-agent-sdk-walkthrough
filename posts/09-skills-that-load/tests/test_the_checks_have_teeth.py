"""Plays the checks on every answer. Each answer passes its own step and fails the next one.

Without this, a check that always passes would look like a finished step. Some checks are there for
a fix that goes wrong, so they pass from the start. Each of those has to fail on an agent with that
mistake in it.
"""

from __future__ import annotations

import shutil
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


MISTAKES = [
    # answer, file, what is right, the mistake, the check that has to notice
    (2, "agent.py", '"PostToolUse"', '"PreToolUse"', "was_refused"),
    (2, "agent.py", "        self._opened.clear()\n", "", "a_second_run"),
    (2, "agent.py", "if name not in self._opened:", "if True:", "says_which_skills"),
    (3, "skills/refund-rules/SKILL.md", "When a", "For every ticket, or when a", "opens_nothing"),
    (3, "skills/refund-rules/SKILL.md", "When a", "x" * 1_600 + " refund. When a", "arrive_whole"),
    (4, "agent.py", 'f"Read(/{HERE}/skills/**)"', '"Read"', "other_files"),
    (4, "agent.py", "/skills/**)", "/**)", "other_files"),
    (5, "agent.py", "name not in offered)", "True)", "nothing_is_missing"),
    (6, "agent.py", 'limits = json.loads(LIMITS.read_text(encoding="utf-8"))',
     'limits = {"refund_limit_usd": 150, "refund_days": 30}', "goes_by_the_file"),
    (6, "agent.py", "<= ticket.price_usd", "<= 10**6", "does_not_trust"),
    (6, "agent.py", "if ticket.price_usd > limits", 'if call["tool_input"]["amount_usd"] > limits',
     "does_not_trust"),
    (6, "agent.py", ', on_failure="block"', "", "fails_refuses"),
]  # fmt: skip


@pytest.mark.parametrize(
    ("step", "file", "right", "mistake", "check"),
    MISTAKES,
    ids=[f"{m[0]}-{m[4]}" for m in MISTAKES],
)
def test_a_mistake_is_noticed(
    tmp_path: Path, step: int, file: str, right: str, mistake: str, check: str
) -> None:
    folder = tmp_path / "agent"
    shutil.copytree(answer(step), folder, ignore=shutil.ignore_patterns("__pycache__"))
    text = (folder / file).read_text(encoding="utf-8")
    assert right in text, f"{right!r} isn't in {file}"
    (folder / file).write_text(text.replace(right, mistake), encoding="utf-8")
    (checks,) = (ROOT / "tests" / "steps").glob(f"test_step_{step}_*.py")
    junit = tmp_path / "result.xml"
    command = [sys.executable, "-m", "pytest", "-q", f"--agent={folder}", "-k", check]
    command += [f"--junit-xml={junit}", "-p", "no:cacheprovider", str(checks)]
    run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    failures = list(ET.parse(junit).getroot().iter("failure"))
    assert failures, run.stdout + run.stderr
    assert all(f.attrib["message"].startswith("Failed: ") for f in failures), run.stdout

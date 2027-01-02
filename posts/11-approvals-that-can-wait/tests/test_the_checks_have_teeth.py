"""Plays the checks on every answer. Each answer passes its own step and fails the next one.

Without this, a check that always passes would look like a finished step. Some checks are there for
a fix that goes wrong, so they pass from the start. Each of those has to fail on an agent with that
mistake in it.
"""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import pytest

from approvals_that_wait.load import LAST_STEP, answer

ROOT = Path(__file__).parents[1]


def _play_checks(step: int, folder: Path) -> tuple[Path, str]:
    """Checks 1 to ``step + 1`` on one answer, in a pytest of their own."""
    checks = [
        str(path)
        for n in range(1, min(step + 1, LAST_STEP) + 1)
        for path in sorted((ROOT / "tests" / "steps").glob(f"test_step_{n}_*.py"))
    ]
    junit = folder / f"answer-{step}.xml"
    command = [sys.executable, "-m", "pytest", "-q", f"--approvals={answer(step)}"]
    command += [f"--junit-xml={junit}", "-p", "no:cacheprovider", *checks]
    run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    return junit, run.stdout + run.stderr


@pytest.fixture(scope="module")
def results(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[dict[int, Future[tuple[Path, str]]]]:
    """All answers, three at a time, because each one plays several jobs."""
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
    assert not any("your code stopped" in message for message in failed.values()), output


MISTAKES = [
    # answer, what is right, the mistake, the check that has to notice
    (1, 'if call["tool_input"]["amount"] <= LIMIT:', "if False:", "small_payment"),
    (1, '_decide("deny", request.reason)', '_decide("deny")', "with_its_reason"),
    (1, "_run(office, _no_prompt(), ", '_run(office, "The owner has answered.", ', "no_prompt"),
    (1, "request.answer is None", "not request.answer", "with_its_reason"),
    (2, 'office.book.find(call_id or "")', 'office.book.last_in(call["session_id"])',
     "own_question"),
    (2, 'request = office.book.find(call_id or "")',
     'last = office.book.last_in(call["session_id"])\n        '
     'text = _question(office, call["tool_input"])\n        '
     "request = last if last and last.question == text else None", "same_payment_again"),
    (3, "{given['amount']:,.2f} USD", "it", "who_and_how_much"),
    (3, " to {supplier}", "", "who_and_how_much"),
    (4, "except Exception as exc:", "except KeyError as exc:", "used_the_next_day"),
    (4, 'return _decide("defer")  # no answer', 'return _decide("deny", "Locked.")  # no answer',
     "used_the_next_day"),
    (4, 'return _decide("defer")  # no answer', 'return _decide("allow")  # no answer',
     "not_a_yes"),
    (4, "if waiting is None or waiting.id != request.call_id:", "if True:", "used_the_next_day"),
    (4, "_run(office, _no_prompt(), ", '_run(office, "The owner has answered.", ',
     "used_the_next_day"),
    (4, "except Exception as exc:", "except __import__('sqlite3').Error as exc:",
     "used_the_next_day"),
    (4, "or amount <= 0", "", "no_sense"),
    (4, "is None:\n        return \"The bank", "is ...:\n        return \"The bank", "no_sense"),
    (4, 'permission_mode="dontAsk",', 'permission_mode="dontAsk", allowed_tools=[PAY],',
     "without_the_hook"),
    (5, 'invoice.status != "open"', "False", "cancelled_invoice"),
    (5, "the invoice is {status} by now", "no", "cancelled_invoice"),
    (5, "> VALID_FOR", "> 9 * VALID_FOR", "old_yes"),
    (5, "VALID_FOR = timedelta(days=7)", "VALID_FOR = timedelta(days=10)", "old_yes"),
    (5, "office.today - request.answered_on", "office.today - request.asked_on", "still_good"),
    (5, "Make the call again, to ask once more.", "Too bad.", "old_yes"),
    (6, "if not office.book.take(request.call_id):",
     "if office.book.find(request.call_id).state != 'waiting':", "pay_once"),
    (6, "office.book.release(request.call_id)", "pass", "put_back"),
    (6, "        try:\n            waiting", "        office.book.close(request.call_id)\n"
     "        try:\n            waiting", "cut_off"),
    (6, "            continue\n        if waiting",
     "            waiting = None\n        if waiting", "run_that_breaks"),
    (6, "except Exception as exc:\n            logger.warning(\"Nobody",
     "except KeyError as exc:\n            logger.warning(\"Nobody", "run_that_breaks"),
    (6, "    for request in office.book.answered():\n"
     "        if not office.book.take(request.call_id):",
     "    found = [(r, office.book.take(r.call_id)) for r in office.book.answered()]\n"
     "    for request, is_mine in found:\n        if not is_mine:", "not_started"),
]  # fmt: skip


@pytest.mark.parametrize(
    ("step", "right", "mistake", "check"), MISTAKES, ids=[f"{m[0]}-{m[3]}" for m in MISTAKES]
)
def test_a_mistake_is_noticed(
    tmp_path: Path, step: int, right: str, mistake: str, check: str
) -> None:
    text = answer(step).read_text(encoding="utf-8")
    assert right in text, f"{right!r} isn't in the answer"
    mine = tmp_path / "approvals.py"
    mine.write_text(text.replace(right, mistake), encoding="utf-8")
    (checks,) = (ROOT / "tests" / "steps").glob(f"test_step_{step}_*.py")
    junit = tmp_path / "result.xml"
    command = [sys.executable, "-m", "pytest", "-q", f"--approvals={mine}", "-k", check]
    command += [f"--junit-xml={junit}", "-p", "no:cacheprovider", str(checks)]
    run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    failures = list(ET.parse(junit).getroot().iter("failure"))
    assert failures, run.stdout + run.stderr
    assert all(f.attrib["message"].startswith("Failed: ") for f in failures), run.stdout

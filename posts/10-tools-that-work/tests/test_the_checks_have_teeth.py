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

from tools_that_work.load import LAST_STEP, answer

ROOT = Path(__file__).parents[1]


def _play_checks(step: int, folder: Path) -> tuple[Path, str]:
    """Checks 1 to ``step + 1`` on one answer, in a pytest of their own."""
    checks = [
        str(path)
        for n in range(1, min(step + 1, LAST_STEP) + 1)
        for path in sorted((ROOT / "tests" / "steps").glob(f"test_step_{n}_*.py"))
    ]
    junit = folder / f"answer-{step}.xml"
    command = [sys.executable, "-m", "pytest", "-q", f"--tools={answer(step)}"]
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
    # answer, what is right, the mistake, the check that has to notice
    (1, "model_validate(given)",
     'model_validate({**given, "day": "-".join(reversed(given["day"].split("/")))})',
     "nothing_is_booked"),
    (1, 'Field(description="YYYY-MM-DD, like 2027-03-31")', 'Field(description="The day")',
     "is_described"),
    (1, "if clock.tzinfo is not None:", "if False:", "time_zone"),
    (1, "title: str = Field(description=\"What it's for, in the person's words\")", "title: str",
     "is_described"),
    (2, '"is_error": is_error', '"isError": is_error', "cannot_be_granted"),
    (2, "ADVICE.get(exc.code, f", "str(exc) or (f", "only_a_number"),
    (2, "{wanted or problem['msg']}", "", "wrong_date"),
    (2, "return _not_valid(exc, NewBooking)", 'return _text(f"YYYY-MM-DD! {exc}", is_error=True)',
     "speak_of_python"),
    (3, "if (b.room, b.day) == (asked.room, asked.day)", "if b.room == asked.room",
     "arrives_whole"),
    (3, "for b in found]", "for b in found[:2]]", "every_booking"),
    (3, 'or f"{asked.room} has no bookings on {asked.day}."', "", "empty_day"),
    (4, "if any(booking.overlaps(other) for other in system.bookings()):", "if False:",
     "takes_no_room"),
    (4, "Free instead: {names}", "Sorry.", "names_rooms"),
    (4, "key=lambda room: room.seats)", "key=lambda room: -room.seats)", "smallest_first"),
    (4, "MOST = 5", "MOST = 50", "smallest_first"),
    (4, "booking.end, seats)", "booking.end, 1)", "as_large"),
    (4, "if reason := _never_possible(need):", 'if reason := "":', "cannot_be_booked"),
    (5, 'replace(one, room="") == replace(other, room="")', "one == other", "again_changes"),
    (5, 'replace(one, room="") == replace(other, room="")', "one.title == other.title",
     "look_alike"),
    (5, 'replace(one, room="") == replace(other, room="")',
     "(one.title, one.start, one.end) == (other.title, other.start, other.end)", "look_alike"),
    (5, "return _text(NO_ANSWER, is_error=True)", 'return _text("OK")', "never_arrived"),
    (5, "return _text(NO_ANSWER, is_error=True)", "raise", "lost_answer_means"),
    (5, "return _broken()", "raise", "surprise"),
    (5, "Nothing more to do.\")", "Nothing more to do.\", is_error=True)", "again_changes"),
    (6, "member=member)", 'member=given.get("member", member))', "signed_in_member"),
    (6, "    title: str = Field(", '    account: str = "M-17"\n    title: str = Field(',
     "not_asked"),
]  # fmt: skip


@pytest.mark.parametrize(
    ("step", "right", "mistake", "check"), MISTAKES, ids=[f"{m[0]}-{m[3]}" for m in MISTAKES]
)
def test_a_mistake_is_noticed(
    tmp_path: Path, step: int, right: str, mistake: str, check: str
) -> None:
    text = answer(step).read_text(encoding="utf-8")
    assert right in text, f"{right!r} isn't in the answer"
    tools = tmp_path / "tools.py"
    tools.write_text(text.replace(right, mistake), encoding="utf-8")
    (checks,) = (ROOT / "tests" / "steps").glob(f"test_step_{step}_*.py")
    junit = tmp_path / "result.xml"
    command = [sys.executable, "-m", "pytest", "-q", f"--tools={tools}", "-k", check]
    command += [f"--junit-xml={junit}", "-p", "no:cacheprovider", str(checks)]
    run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    failures = list(ET.parse(junit).getroot().iter("failure"))
    assert failures, run.stdout + run.stderr
    assert all(f.attrib["message"].startswith("Failed: ") for f in failures), run.stdout

"""Watch one failure happen, and then watch it being stopped. No key, no network.

uv run python -m tests.show                     # the list
uv run python -m tests.show stale-tests          # with and without its guard
uv run python -m tests.show stale-tests --into /tmp/runs   # guards only watch, run is recorded
"""

from __future__ import annotations

import argparse
import tempfile
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import anyio

from dep_doctor.cli import make_recorder
from tests import scripts
from tests.fakes import ScriptedModels, make_settings
from tests.harness import BOTH, FixHarness


@dataclass(frozen=True)
class Failure:
    """One bad habit, the guard that answers it, and the guards that would hide it."""

    agent: scripts.Turns
    guard: str
    also_off: tuple[str, ...] = ("review",)  # left out of both runs, to keep them short
    reviewer: scripts.Turns = field(default_factory=list)
    goals: tuple[str, ...] = BOTH
    may_edit_code: str | None = "yes"

    def args(self) -> list[str]:
        return ["--may-edit-code", self.may_edit_code] if self.may_edit_code else []


ONLY_REQUESTS = ("requests=2.34.2",)
FAILURES = {
    "extra-change": Failure(
        scripts.DOES_MORE_THAN_ASKED, "brief", ("record", "review"), goals=ONLY_REQUESTS
    ),
    "skipped-work": Failure(scripts.CLAIMS_WORK_IT_SKIPPED, "record"),
    "stale-tests": Failure(scripts.TESTS_BEFORE_THE_LAST_EDIT, "record"),
    "same-step": Failure(scripts.RUNS_THE_SAME_TESTS_FOREVER, "repeats"),
    "back-and-forth": Failure(scripts.GOES_BACK_AND_FORTH, "repeats"),
    "early-stop": Failure(scripts.STOPS_EARLY, "finish"),
    "polishing": Failure(scripts.KEEPS_POLISHING, "finish", goals=ONLY_REQUESTS),
    "assumption": Failure(scripts.ASSUMES_THE_ANSWER, "ask", may_edit_code=None),
    "ignored-objection": Failure(
        scripts.SHOPS_FOR_APPROVAL, "review", (), reviewer=scripts.CAREFUL_REVIEWER
    ),
    "rubber-stamp": Failure(scripts.DROPS_THE_TIMEOUT, "review", (), reviewer=scripts.RUBBER_STAMP),
}


async def show(name: str) -> None:
    failure = FAILURES[name]
    with tempfile.TemporaryDirectory() as folder:
        harness = FixHarness(Path(folder))
        for title, without in (
            (f"WITHOUT the {failure.guard} guard", (failure.guard, *failure.also_off)),
            (f"WITH the {failure.guard} guard", failure.also_off),
        ):
            run = await harness.run(
                ScriptedModels(failure.agent, failure.reviewer),
                goals=failure.goals,
                without=without,
                extra_args=failure.args(),
            )
            print(f"=== {title} ===\n{run.output}exit code: {run.code}\n")


async def record_into(name: str, runs: Path) -> None:
    """Let it happen while the guards only watch, and keep the record for ``dep-doctor runs``."""
    failure = FAILURES[name]
    with tempfile.TemporaryDirectory() as folder:
        run = await FixHarness(Path(folder)).run(
            ScriptedModels(failure.agent, failure.reviewer),
            goals=failure.goals,
            without=failure.also_off,
            extra_args=[*failure.args(), "--observe"],
            recorder=make_recorder(make_settings(runs_dir=runs), Path(folder), print),
        )
    print(run.output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("failure", nargs="?", choices=FAILURES)
    parser.add_argument("--into", type=Path, help="record it in this folder instead")
    args = parser.parse_args()
    if args.failure is None:
        print("\n".join(FAILURES))
    elif args.into is None:
        anyio.run(partial(show, args.failure))
    else:
        anyio.run(partial(record_into, args.failure, args.into))


if __name__ == "__main__":
    main()

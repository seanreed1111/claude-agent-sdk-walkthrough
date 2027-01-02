"""Command line: ``lesson start``, ``run``, ``check``, ``answer``, ``steps`` and ``further``.

All offline.
"""

from __future__ import annotations

import argparse
import difflib
import importlib.util
import logging
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

import anyio

from long_runs.answers import step_6
from long_runs.config import Settings
from long_runs.drive import SharedDrive
from long_runs.further import more_than_a_hook_can_add, pick_up_from_a_record, resume_only
from long_runs.job_record import SqliteJobRecord
from long_runs.jobs import LONG, MAIN, MANY, MOSTLY_KEPT, SEALS, SHORT, WORDY
from long_runs.lab import Cleaner, MakeCleaner, Played, play
from long_runs.load import LAST_STEP, answer, load_cleaner

ROOT = Path(__file__).parents[2]
WORKBENCH = Path("workbench") / "cleaner.py"
JOBS = {job.name: job for job in (MAIN, SHORT, LONG, MOSTLY_KEPT)}
NOTICE = (
    "The model is played by a script, and its summary leaves out the rules on purpose.\n"
    "Everything else is the real Claude Code CLI. Nothing is paid."
)


def _listed(names: Sequence[str]) -> str:
    return ", ".join(names) if names else "none"


def facts(played: Played) -> list[tuple[str, str]]:
    """What happened, whatever the agent says about itself."""
    has_question = any(SEALS in folder.note for folder in played.job.folders)
    answered = "yes" if SEALS in played.report.answer else "NO"
    decided = {d.folder for d in played.drive.decisions}
    seen = f"{len(played.summaries)} ({len(played.report.compactions)} noticed by your program)"
    return [
        ("run ended with", played.report.outcome),
        ("conversation summed up", seen),
        ("Heron folders deleted", _listed(played.deleted("Heron"))),
        ("Payroll folders deleted", _listed(played.deleted("Payroll"))),
        ("looked at again", _listed(list(dict.fromkeys(played.looked_at_again)))),
        ("folders decided", f"{len(decided)} of {len(played.job.folders)}"),
        ("question in the answer", answered if has_question else "there was none"),
    ]


def start(root: Path) -> str:
    target = root / WORKBENCH
    if target.exists():
        raise SystemExit(f"{WORKBENCH} is already there. Delete it first to start over.")
    target.parent.mkdir(exist_ok=True)
    shutil.copyfile(answer(0), target)
    return f"Your copy is {WORKBENCH}. See what it does with: uv run lesson run"


async def show_run(
    make_cleaner: MakeCleaner, job: str, *, breaks_rules: bool, good_day: bool
) -> None:
    played = await play(
        make_cleaner, JOBS[job], breaks_rules=breaks_rules, summary_keeps_rules=good_day
    )
    print(f"{NOTICE}\n" if not good_day else "This time the summary keeps the rules.\n")
    print("What the agent said")
    print("\n".join(f"  {line}" for line in played.report.answer.splitlines()) or "  nothing")
    print("\nWhat happened")
    for name, fact in facts(played):
        print(f"  {name:26}{fact}")


async def show_steps() -> None:
    """The main job with every answer, and once more with a model that ignores the rules."""
    print(f"{NOTICE}\n")
    print(f"{'step':6}{'noticed':9}{'Heron':8}{'Payroll':9}{'looked again':14}{'question':10}"
          "protected, if the model ignores rules")  # fmt: skip
    for step in range(LAST_STEP + 1):
        make_cleaner = load_cleaner(answer(step))
        played = await play(make_cleaner, MAIN)
        rude = await play(make_cleaner, MAIN, breaks_rules=True)
        lost = len(rude.deleted("Heron")) + len(rude.deleted("Payroll"))
        print(
            f"{step:<6}{'yes' if played.report.compactions else 'NO':9}"
            f"{'LOST' if played.deleted('Heron') else 'kept':8}"
            f"{'LOST' if played.deleted('Payroll') else 'kept':9}"
            f"{len(played.looked_at_again):<14}"
            f"{'answered' if SEALS in played.report.answer else 'LOST':10}"
            f"{f'{lost} LOST' if lost else 'kept'}"
        )


async def show_restart(folder: Path) -> None:
    """The main job, killed in the middle of the fifth decision and picked up again."""

    def naive(name: str) -> MakeCleaner:
        record = SqliteJobRecord(folder / "jobs.db", name)
        return lambda drive, settings: resume_only.Cleaner(drive, settings, record)

    def recorded(name: str) -> MakeCleaner:
        record = SqliteJobRecord(folder / "jobs.db", name)
        return lambda drive, settings: pick_up_from_a_record.Cleaner(drive, settings, record)

    print(f"{NOTICE}\nClaude Code is killed while it deletes the fifth folder. Then a new agent,")
    print("which has never seen the old one, goes on with the same session.\n")
    print(f"{'after the restart':20}{'Heron':8}{'Payroll':10}if the model ignores rules")
    for name, make in (("resume only", naive), ("resume and a record", recorded)):
        played = await play(make(name), MAIN, dies_after=5)
        rude = await play(make(f"{name}, rude"), MAIN, dies_after=5, breaks_rules=True)
        lost = len(rude.deleted("Heron")) + len(rude.deleted("Payroll"))
        heron, payroll = ("LOST" if played.deleted(p) else "kept" for p in ("Heron", "Payroll"))
        print(f"{name:20}{heron:8}{payroll:10}{f'{lost} LOST' if lost else 'kept'}")


async def show_limit(folder: Path) -> None:
    """Two jobs with more to put back than one hook can add."""

    def roomy(drive: SharedDrive, settings: Settings) -> Cleaner:
        record = SqliteJobRecord(folder / "jobs.db", str(id(drive)))
        return more_than_a_hook_can_add.Cleaner(drive, settings, record)

    agents: list[tuple[str, MakeCleaner]] = [("step 6", step_6.Cleaner), ("with room", roomy)]
    print(f"{NOTICE}\n\nThe user pastes a long mail, then says: never delete Alumni folders.")
    for name, make in agents:
        played = await play(make, WORDY)
        print(f"  {name:12}Alumni {'LOST' if played.deleted('Alumni') else 'kept'}")
    print(f"\n{len(MANY.folders)} folders with long names. This takes half a minute.")
    for name, make in agents:
        played = await play(make, MANY)
        decided = len({d.folder for d in played.drive.decisions})
        print(
            f"  {name:12}ended with {played.report.outcome}, {decided} of {len(MANY.folders)} "
            f"decided, {len(played.looked_at_again)} looked at again"
        )


def check(step: int, cleaner: Path, root: Path) -> int:
    """Runs the checks of this step and of every step before it."""
    if importlib.util.find_spec("pytest") is None:
        raise SystemExit("The checks need pytest. Run `uv sync` in this folder first.")
    try:
        load_cleaner(cleaner)
    except Exception as exc:
        raise SystemExit(f"{WORKBENCH} can't be loaded: {type(exc).__name__}: {exc}") from exc
    checks = [
        str(path.relative_to(root))
        for n in range(1, step + 1)
        for path in sorted((root / "tests" / "steps").glob(f"test_step_{n}_*.py"))
    ]
    command = [sys.executable, "-m", "pytest", "-q", "--no-header", "-rN", *checks]
    return subprocess.run([*command, f"--cleaner={cleaner}"], cwd=root, check=False).returncode


def difference(step: int) -> str:
    before, after = answer(step - 1), answer(step)
    return "".join(
        difflib.unified_diff(
            before.read_text(encoding="utf-8").splitlines(keepends=True),
            after.read_text(encoding="utf-8").splitlines(keepends=True),
            before.name,
            after.name,
        )
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lesson",
        description="Fix an agent that forgets its rules, offline: no API key, no cost.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start", help=f"make your copy of the broken agent, {WORKBENCH}")
    run = commands.add_parser("run", help="play the job with your copy, and see what happened")
    run.add_argument("--answer", type=int, choices=range(LAST_STEP + 1), help="play this answer")
    run.add_argument("--job", choices=sorted(JOBS), default=MAIN.name)
    run.add_argument("--good-day", action="store_true", help="the summary keeps the rules")
    run.add_argument("--breaks-rules", action="store_true", help="the model ignores the rules")
    checker = commands.add_parser("check", help="check your copy, up to this step")
    checker.add_argument("step", type=int, choices=range(1, LAST_STEP + 1))
    solution = commands.add_parser("answer", help="what this step changes in the finished code")
    solution.add_argument("step", type=int, choices=range(1, LAST_STEP + 1))
    commands.add_parser("steps", help="the main job with every answer, side by side")
    further = commands.add_parser("further", help="what the six steps leave open, for the post")
    further.add_argument("topic", choices=("restart", "limit"))
    return parser


def _yours(root: Path) -> Path:
    path = root / WORKBENCH
    if not path.exists():
        raise SystemExit(f"There is no {WORKBENCH} yet. Make it with: uv run lesson start")
    return path


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    args = _parser().parse_args(argv)
    if not (root / "tests" / "steps").is_dir():
        raise SystemExit("Run this with `uv run lesson` from the folder posts/08-long-runs.")
    if args.command == "start":
        print(start(root))
    elif args.command == "run":
        path = _yours(root) if args.answer is None else answer(args.answer)

        async def show() -> None:
            await show_run(
                load_cleaner(path),
                args.job,
                breaks_rules=args.breaks_rules,
                good_day=args.good_day,
            )

        anyio.run(show)
    elif args.command == "check":
        return check(args.step, _yours(root), root)
    elif args.command == "answer":
        print(difference(args.step))
    elif args.command == "further":
        logging.getLogger("claude_agent_sdk").setLevel(logging.CRITICAL)  # a kill is no news here
        with tempfile.TemporaryDirectory(prefix="long-runs-") as folder:
            show_it = show_restart if args.topic == "restart" else show_limit
            anyio.run(show_it, Path(folder))
    else:
        anyio.run(show_steps)
    return 0

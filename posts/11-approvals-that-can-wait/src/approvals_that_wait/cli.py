"""Command line: ``lesson start``, ``run``, ``check``, ``answer`` and ``steps``."""

from __future__ import annotations

import argparse
import difflib
import importlib.util
import logging
import shutil
import subprocess
import sys
from collections.abc import Sequence
from functools import partial
from pathlib import Path

import anyio

from approvals_that_wait.jobs import CRASH, EASY, LATE, LOST, MAIN, OTHER, REFUSED, dollars
from approvals_that_wait.lab import Load, Played, play
from approvals_that_wait.load import LAST_STEP, answer, load_approvals

ROOT = Path(__file__).parents[2]
WORKBENCH = Path("workbench") / "approvals.py"
JOBS = {job.name: job for job in (MAIN, EASY, REFUSED, OTHER, LATE, CRASH, LOST)}
NOTICE = (
    "The model and the owner are played by a script. Everything else is the real\n"
    "Claude Code CLI. Nothing is paid."
)


def days(played: Played) -> list[str]:
    """What happened, with the day in front of each new day."""
    lines, last = [], None
    for event in played.events:
        day = "" if event.day == last else f"{event.day:%a} {event.day:%b} {event.day.day}"
        lines.append(f"  {day:12}{event.what}")
        last = event.day
    return lines or ["  nobody was asked"]


def money(played: Played) -> list[str]:
    """What the bank has on record for each invoice."""
    lines = []
    for paper in played.job.papers:
        problem = played.problems.get(paper.name)
        words = problem.upper() if problem else "ok"
        lines.append(f"  {paper.name:12}{paper.invoice:7}{dollars(paper.amount):>7}  {words}")
    return lines


def unclear(played: Played) -> list[str]:
    return [f"  {q.question}" for q in played.questions if q.state == "taken"]


def start(root: Path) -> str:
    target = root / WORKBENCH
    if target.exists():
        raise SystemExit(f"{WORKBENCH} is already there. Delete it first to start over.")
    target.parent.mkdir(exist_ok=True)
    shutil.copyfile(answer(0), target)
    return f"Your copy is {WORKBENCH}. See what it does with: uv run lesson run"


async def show_run(load: Load, job: str, *, loses_hooks: bool) -> None:
    played = await play(load, JOBS[job], loses_hooks=loses_hooks)
    print(f"{NOTICE}\n")
    print("What happened")
    print("\n".join(days(played)))
    print("\nWhat the agent said")
    print("\n".join(f"  {line:.100}" for line in played.said) or "  nothing")
    print("\nWhat the bank says")
    print("\n".join(money(played)))
    if left := unclear(played):
        print("\nFor a person to check: started, and never heard of again")
        print("\n".join(left))


async def show_steps() -> None:
    """The main job with every answer."""
    print(f"{NOTICE}\n")
    names = [paper.name for paper in MAIN.papers]
    print(f"{'step':6}{''.join(f'{name:11}' for name in names)}".rstrip())
    for step in range(LAST_STEP + 1):
        played = await play(partial(load_approvals, answer(step)), MAIN)
        marks = "".join(f"{'WRONG' if name in played.problems else 'ok':11}" for name in names)
        print(f"{step:<6}{marks}".rstrip())


def check(step: int, approvals: Path, root: Path) -> int:
    """Runs the checks of this step and of every step before it."""
    if importlib.util.find_spec("pytest") is None:
        raise SystemExit("The checks need pytest. Run `uv sync` in this folder first.")
    try:
        load_approvals(approvals)
    except Exception as exc:
        raise SystemExit(f"{WORKBENCH} can't be loaded: {type(exc).__name__}: {exc}") from exc
    checks = [
        str(path.relative_to(root))
        for n in range(1, step + 1)
        for path in sorted((root / "tests" / "steps").glob(f"test_step_{n}_*.py"))
    ]
    command = [sys.executable, "-m", "pytest", "-q", "--no-header", "-rN", *checks]
    return subprocess.run([*command, f"--approvals={approvals}"], cwd=root, check=False).returncode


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
        description="Teach an agent to wait for a yes, offline: no API key, no cost.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start", help=f"make your copy of the first version, {WORKBENCH}")
    run = commands.add_parser("run", help="play some days with your code, and see what was paid")
    run.add_argument("--answer", type=int, choices=range(LAST_STEP + 1), help="play this answer")
    run.add_argument("--job", choices=sorted(JOBS), default=MAIN.name)
    run.add_argument(
        "--loses-hooks", action="store_true", help="as if you had forgotten them in resume()"
    )
    checker = commands.add_parser("check", help="check your code, up to this step")
    checker.add_argument("step", type=int, choices=range(1, LAST_STEP + 1))
    solution = commands.add_parser("answer", help="what this step changes in the finished code")
    solution.add_argument("step", type=int, choices=range(1, LAST_STEP + 1))
    commands.add_parser("steps", help="the main job with every answer, side by side")
    return parser


def _yours(root: Path) -> Path:
    path = root / WORKBENCH
    if not path.exists():
        raise SystemExit(f"There is no {WORKBENCH} yet. Make it with: uv run lesson start")
    return path


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    args = _parser().parse_args(argv)
    if not (root / "tests" / "steps").is_dir():
        where = "posts/11-approvals-that-can-wait"
        raise SystemExit(f"Run this with `uv run lesson` from the folder {where}.")
    logging.basicConfig(format="log: %(message)s", level=logging.WARNING)
    # When a run is cut off, the SDK can't answer its CLI any more, and says so at length.
    logging.getLogger("asyncio").setLevel(logging.CRITICAL)
    if args.command == "start":
        print(start(root))
    elif args.command == "run":
        path = _yours(root) if args.answer is None else answer(args.answer)
        load = partial(load_approvals, path)
        anyio.run(partial(show_run, load, args.job, loses_hooks=args.loses_hooks))
    elif args.command == "check":
        return check(args.step, _yours(root), root)
    elif args.command == "answer":
        print(difference(args.step))
    else:
        anyio.run(show_steps)
    return 0

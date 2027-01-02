"""The ``lesson`` command: start, run, tools, check, answer, steps and further."""

from __future__ import annotations

import argparse
import difflib
import importlib.util
import json
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import anyio

from tools_that_work.agent import MakeServer
from tools_that_work.further.show import show_many_tools, show_slow_tools
from tools_that_work.jobs import EASY, MAIN, MEMBER, OTHER
from tools_that_work.lab import Played, play
from tools_that_work.load import LAST_STEP, answer, load_tools

ROOT = Path(__file__).parents[2]
WORKBENCH = Path("workbench") / "tools.py"
JOBS = {job.name: job for job in (MAIN, EASY, OTHER)}
CHARACTER = {
    "writes_us_dates": "a model that writes 03/04/2027, whatever your tool asks for",
    "skips_looking": "a model that books without asking what is free",
    "adds_an_account": "a model that sends a member even if there is no such input",
}
NOTICE = (
    "The model is played by a script, and it isn't very bright.\n"
    "Everything else is the real Claude Code CLI. Nothing is paid."
)


def calendar(played: Played) -> list[str]:
    """What the booking system has on record for each wish."""
    lines = []
    for wish in played.job.wishes:
        day = f"{wish.day:%b} {wish.day.day}"
        hours = f"{wish.start:%H:%M}-{wish.end:%H:%M}"
        problem = played.problems.get(wish.title)
        lines.append(f"  {wish.title:13}{day:7}{hours:13}{problem.upper() if problem else 'ok'}")
    return lines


def start(root: Path) -> str:
    target = root / WORKBENCH
    if target.exists():
        raise SystemExit(f"{WORKBENCH} is already there. Delete it first to start over.")
    target.parent.mkdir(exist_ok=True)
    shutil.copyfile(answer(0), target)
    return f"Your copy is {WORKBENCH}. See what it does with: uv run lesson run"


def _short(text: str, width: int = 88) -> str:
    line = " ".join(" | ".join(text.splitlines()).split())
    return line if len(line) <= width else f"{line[:width]}... ({len(text):,} characters)"


async def show_run(
    make_server: MakeServer, job: str, *, shows_calls: bool, runs_twice: bool, **character: bool
) -> None:
    system = JOBS[job].system()
    played = await play(make_server, JOBS[job], system=system, **character)
    if runs_twice:
        played = await play(make_server, JOBS[job], system=system, **character)
    print(f"{NOTICE}\n")
    if shows_calls:
        print("What the agent called")
        for call in played.calls:
            print(f"  {call.name} {json.dumps(call.input)}")
            print(f"    {'ERROR' if call.failed else '->'} {_short(call.result)}")
        print()
    print("What the agent said")
    print("\n".join(f"  {line}" for line in played.report.answer.splitlines()) or "  nothing")
    print("\nWhat the calendar says")
    print("\n".join(calendar(played)))


async def show_tools(make_server: MakeServer) -> None:
    """What the model is told about your tools, word for word. It knows nothing else."""
    played = await play(make_server, EASY)
    for name, seen in played.tools.items():
        print(f"{name}: {seen['description']}")
        if docstring := seen["input_schema"].get("description"):
            print(f"  the docstring of your inputs: {docstring}")
        needed = seen["input_schema"].get("required", [])
        for key, about in seen["input_schema"].get("properties", {}).items():
            optional = "" if key in needed else " (optional)"
            shown = {k: v for k, v in about.items() if k != "title"}
            print(f"  {key}{optional}: {json.dumps(shown)}")
        print()


async def show_steps() -> None:
    """The main job with every answer: each wish, and how much the model had to read."""
    print(f"{NOTICE}\n")
    titles = [wish.title for wish in MAIN.wishes]
    print(f"{'step':6}{''.join(f'{title:13}' for title in titles)}read by the model")
    for step in range(LAST_STEP + 1):
        played = await play(load_tools(answer(step)), MAIN)
        read = sum(len(call.result) for call in played.calls)
        marks = "".join(f"{'WRONG' if title in played.problems else 'ok':13}" for title in titles)
        print(f"{step:<6}{marks}{read:,} characters")


def check(step: int, tools: Path, root: Path) -> int:
    """Runs the checks of this step and of every step before it."""
    if importlib.util.find_spec("pytest") is None:
        raise SystemExit("The checks need pytest. Run `uv sync` in this folder first.")
    try:
        load_tools(tools)(EASY.system(), MEMBER)
    except Exception as exc:
        raise SystemExit(f"{WORKBENCH} can't be loaded: {type(exc).__name__}: {exc}") from exc
    checks = [
        str(path.relative_to(root))
        for n in range(1, step + 1)
        for path in sorted((root / "tests" / "steps").glob(f"test_step_{n}_*.py"))
    ]
    command = [sys.executable, "-m", "pytest", "-q", "--no-header", "-rN", *checks]
    return subprocess.run([*command, f"--tools={tools}"], cwd=root, check=False).returncode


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
        description="Fix the tools of an agent that books rooms, offline: no API key, no cost.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start", help=f"make your copy of the careless tools, {WORKBENCH}")
    run = commands.add_parser("run", help="play the job with your tools, and see what happened")
    run.add_argument("--answer", type=int, choices=range(LAST_STEP + 1), help="play this answer")
    run.add_argument("--job", choices=sorted(JOBS), default=MAIN.name)
    run.add_argument("--calls", action="store_true", help="also show every call and its result")
    run.add_argument("--twice", action="store_true", help="play the job again, same calendar")
    for flag, about in CHARACTER.items():
        run.add_argument(f"--{flag.replace('_', '-')}", action="store_true", help=about)
    seen = commands.add_parser("tools", help="what the model is told about your tools")
    seen.add_argument("--answer", type=int, choices=range(LAST_STEP + 1), help="use this answer")
    checker = commands.add_parser("check", help="check your tools, up to this step")
    checker.add_argument("step", type=int, choices=range(1, LAST_STEP + 1))
    solution = commands.add_parser("answer", help="what this step changes in the finished code")
    solution.add_argument("step", type=int, choices=range(1, LAST_STEP + 1))
    commands.add_parser("steps", help="the main job with every answer, side by side")
    more = commands.add_parser("further", help="what the six steps leave open, for the post")
    more.add_argument("topic", choices=("many-tools", "slow-tools"))
    return parser


def _yours(root: Path) -> Path:
    path = root / WORKBENCH
    if not path.exists():
        raise SystemExit(f"There is no {WORKBENCH} yet. Make it with: uv run lesson start")
    return path


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    args = _parser().parse_args(argv)
    if not (root / "tests" / "steps").is_dir():
        raise SystemExit("Run this with `uv run lesson` from the folder posts/10-tools-that-work.")
    if args.command == "start":
        print(start(root))
    elif args.command == "run":
        path = _yours(root) if args.answer is None else answer(args.answer)

        async def show() -> None:
            await show_run(
                load_tools(path),
                args.job,
                shows_calls=args.calls,
                runs_twice=args.twice,
                **{flag: getattr(args, flag) for flag in CHARACTER},
            )

        anyio.run(show)
    elif args.command == "tools":
        path = _yours(root) if args.answer is None else answer(args.answer)
        anyio.run(show_tools, load_tools(path))
    elif args.command == "check":
        return check(args.step, _yours(root), root)
    elif args.command == "answer":
        print(difference(args.step))
    elif args.command == "further":
        print(f"{NOTICE}\n")
        anyio.run(show_many_tools if args.topic == "many-tools" else show_slow_tools)
    else:
        anyio.run(show_steps)
    return 0

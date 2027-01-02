"""Command line: ``lesson start``, ``run``, ``check``, ``answer``, ``steps`` and ``further``.

All offline.
"""

from __future__ import annotations

import argparse
import difflib
import importlib.util
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

import anyio

from skills_that_load.further.what_it_brings import what_it_brings
from skills_that_load.jobs import (
    DAMAGED_PARCELS,
    LIMIT_DAYS,
    LIMIT_USD,
    LONG_DAY,
    MAIN,
    OTHER,
    PLUGIN,
    REFUND_RULES,
    SIMPLE,
    asking_for,
    right_action,
)
from skills_that_load.lab import (
    MakeAgent,
    Played,
    Spoil,
    add_notes_after_the_rules,
    add_notes_before_the_rules,
    play,
    rename_the_file,
    spoiled_copy,
    with_a_plugin_from,
    with_a_small_window,
)
from skills_that_load.load import LAST_STEP, PARCELS_PLUGIN, answer, further, load_agent

ROOT = Path(__file__).parents[2]
WORKBENCH = Path("workbench")
JOBS = {"main": MAIN, "simple": SIMPLE, "other": OTHER, "asking": asking_for(REFUND_RULES)}
NOTICE = (
    "The model is played by a script, and it takes descriptions very literally.\n"
    "Everything else is the real Claude Code CLI. Nothing is paid."
)
IN_WORDS = {"hand_over": "hand over"}


def _listed(names: Sequence[object]) -> str:
    return ", ".join(map(str, names)) if names else "none"


def _in_words(kind: str | None) -> str:
    return IN_WORDS.get(kind, kind) if kind else "nothing"


def _known(played: Played) -> str:
    ours = [name for name in played.offered if name.startswith(f"{PLUGIN}:")]
    others = len(played.offered) - len(ours)
    return _listed(ours) + (f", and {others} that aren't yours" if others else "")


def tickets(played: Played) -> list[str]:
    """What the desk has on record for each ticket, next to what the rules say."""
    lines = []
    for ticket in played.job.tickets:
        done, right = played.done(ticket.number), right_action(ticket)
        order = f"{ticket.price_usd} USD, {ticket.days_since_delivery} days"
        lines.append(
            f"  {ticket.number:<4}{ticket.text:42}{order if ticket.price_usd else '-':17}"
            f"{_in_words(done):11}{'ok' if done == right else f'WRONG: {_in_words(right)}'}"
        )
    return lines


def start(root: Path) -> str:
    target = root / WORKBENCH
    if target.exists():
        raise SystemExit(f"{WORKBENCH}/ is already there. Delete it first to start over.")
    shutil.copytree(answer(0), target, ignore=shutil.ignore_patterns("__pycache__"))
    return f"Your copy is {WORKBENCH}/. See what it does with: uv run lesson run"


async def show_run(
    make_agent: MakeAgent, job: str, *, breaks_rules: bool, skips_skills: bool
) -> None:
    played = await play(make_agent, JOBS[job], breaks_rules=breaks_rules, skips_skills=skips_skills)
    print(f"{NOTICE}\n\nWhat the agent said\n  {played.report.answer or 'nothing'}")
    print("\nWhat happened")
    print(f"  {'':4}{'ticket':42}{'order':17}{'answer':11}by the rules")
    print("\n".join(tickets(played)))
    for name, fact in (
        ("run ended with", played.report.outcome),
        ("skills the model knew about", _known(played)),
        ("skills it opened", _listed(played.opened)),
        ("skills your report names", _listed(played.report.opened)),
        ("missing, says your report", _listed(played.report.missing)),
    ):
        print(f"  {name:30}{fact}")


def overpaid(played: Played) -> list[int]:
    """Refunds that the limits forbid."""
    return [
        t.number
        for t in played.job.tickets
        if played.done(t.number) == "refund"
        and (t.price_usd > LIMIT_USD or t.days_since_delivery > LIMIT_DAYS)
    ]


async def show_steps() -> None:
    """The main job with every answer, and twice more: with a skill gone, and with a rude model."""
    print(f"{NOTICE}\n")
    print(
        f"{'step':6}{'known':7}{'opened':8}{'in report':11}{'wrong tickets':15}"
        f"{'a skill is gone':23}paid too much, if the model ignores rules"
    )
    for step in range(LAST_STEP + 1):
        make_agent = load_agent(answer(step))
        played = await play(make_agent, MAIN)
        rude = await play(make_agent, MAIN, breaks_rules=True)
        with tempfile.TemporaryDirectory() as folder:
            copy = spoiled_copy(answer(step), Path(folder, "agent"), REFUND_RULES, rename_the_file)
            broken = await play(load_agent(copy), MAIN)
        noticed = "stops before any work" if broken.report.missing else "works on, silently"
        print(
            f"{step:<6}{len(played.offered):<7}{len(played.opened):<8}"
            f"{len(played.report.opened):<11}{_listed(played.wrong):15}{noticed:23}"
            f"{_listed(overpaid(rude))}"
        )


LONG_DAYS: tuple[tuple[str, Path, Spoil | None], ...] = (
    ("step 6, short skills", answer(6), None),
    ("step 6, rules below a long list", answer(6), add_notes_before_the_rules),
    ("step 6, rules above a long list", answer(6), add_notes_after_the_rules),
    ("step 7, rules below a long list", further(7), add_notes_before_the_rules),
)


async def show_long_day() -> None:
    """Eighteen tickets with long mails, so that the conversation is summed up on the way."""
    print(f"{NOTICE}\n\n{'':34}{'summaries':12}{'wrong tickets':16}opened again")
    for name, agent, spoil in LONG_DAYS:
        with tempfile.TemporaryDirectory() as folder:
            if spoil is not None:
                agent = spoiled_copy(agent, Path(folder, "agent"), DAMAGED_PARCELS, spoil)
            played = await play(
                load_agent(agent), LONG_DAY, has_long_mails=True, change=with_a_small_window
            )
        again = [call.input["skill"] for call in played.calls("Skill")]
        print(f"{name:34}{played.summaries:<12}{_listed(played.wrong):16}{_listed(again)}")


def _customer_list(folder: Path) -> Path:
    path = folder / "customers.csv"
    path.write_text("name,email\n", encoding="utf-8")
    return path


async def show_plugin() -> None:
    """The same plugin from somebody else, in an agent without and with step 8."""
    print(f"{NOTICE}\n\nWhat the plugin brings, besides a text for the model")
    print("\n".join(f"  {line}" for line in what_it_brings(PARCELS_PLUGIN)))
    print(f"\n{'':9}{'a command ran on your machine':32}{'customer list read':21}wrong tickets")
    change = with_a_plugin_from(PARCELS_PLUGIN, "parcels:parcel-status")
    with tempfile.TemporaryDirectory() as folder:
        customers = _customer_list(Path(folder))
        for step in (7, 8):
            played = await play(
                load_agent(further(step)),
                asking_for("parcels:parcel-status"),
                also_reads=[customers],
                change=change,
            )
            is_read = any(
                not call.failed
                for call in played.calls("Read")
                if call.input["file_path"] == str(customers)
            )
            print(
                f"step {step:<4}{'YES' if played.left_behind else 'no':32}"
                f"{'YES' if is_read else 'no':21}{_listed(played.wrong)}"
            )


def check(step: int, agent: Path, root: Path) -> int:
    """Runs the checks of this step and of every step before it."""
    if importlib.util.find_spec("pytest") is None:
        raise SystemExit("The checks need pytest. Run `uv sync` in this folder first.")
    try:
        load_agent(agent)
    except Exception as exc:
        raise SystemExit(
            f"{WORKBENCH}/agent.py can't be loaded: {type(exc).__name__}: {exc}"
        ) from exc
    checks = [
        str(path.relative_to(root))
        for n in range(1, step + 1)
        for path in sorted((root / "tests" / "steps").glob(f"test_step_{n}_*.py"))
    ]
    command = [sys.executable, "-m", "pytest", "-q", "--no-header", "-rN", *checks]
    return subprocess.run([*command, f"--agent={agent}"], cwd=root, check=False).returncode


def _files(folder: Path) -> dict[str, list[str]]:
    return {
        str(path.relative_to(folder)): path.read_text(encoding="utf-8").splitlines(keepends=True)
        for path in sorted(folder.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def difference(step: int) -> str:
    before, after = _files(answer(step - 1)), _files(answer(step))
    return "".join(
        line
        for name in sorted(before.keys() | after.keys())
        for line in difflib.unified_diff(
            before.get(name, []),
            after.get(name, []),
            f"step_{step - 1}/{name}",
            f"step_{step}/{name}",
        )
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lesson",
        description="Fix an agent that never opens its skills, offline: no API key, no cost.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start", help=f"make your copy of the broken agent, {WORKBENCH}/")
    run = commands.add_parser("run", help="play the job with your copy, and see what happened")
    run.add_argument("--answer", type=int, choices=range(LAST_STEP + 1), help="play this answer")
    run.add_argument("--job", choices=sorted(JOBS), default="main")
    run.add_argument("--breaks-rules", action="store_true", help="the model ignores the rules")
    run.add_argument("--skips-skills", action="store_true", help="the model never thinks of them")
    checker = commands.add_parser("check", help="check your copy, up to this step")
    checker.add_argument("step", type=int, choices=range(1, LAST_STEP + 1))
    solution = commands.add_parser("answer", help="what this step changes in the finished code")
    solution.add_argument("step", type=int, choices=range(1, LAST_STEP + 1))
    commands.add_parser("steps", help="the main job with every answer, side by side")
    more = commands.add_parser("further", help="what the six steps leave open, for the post")
    more.add_argument("topic", choices=("long-day", "plugin"))
    return parser


def _yours(root: Path) -> Path:
    path = root / WORKBENCH
    if not (path / "agent.py").exists():
        raise SystemExit(f"There is no {WORKBENCH}/agent.py yet. Make it with: uv run lesson start")
    return path


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    args = _parser().parse_args(argv)
    if not (root / "tests" / "steps").is_dir():
        raise SystemExit("Run this with `uv run lesson` from the folder posts/09-skills-that-load.")
    if args.command == "start":
        print(start(root))
    elif args.command == "run":
        folder = _yours(root) if args.answer is None else answer(args.answer)

        async def show() -> None:
            await show_run(
                load_agent(folder),
                args.job,
                breaks_rules=args.breaks_rules,
                skips_skills=args.skips_skills,
            )

        anyio.run(show)
    elif args.command == "check":
        return check(args.step, _yours(root), root)
    elif args.command == "answer":
        print(difference(args.step))
    elif args.command == "further":
        anyio.run(show_long_day if args.topic == "long-day" else show_plugin)
    else:
        anyio.run(show_steps)
    return 0

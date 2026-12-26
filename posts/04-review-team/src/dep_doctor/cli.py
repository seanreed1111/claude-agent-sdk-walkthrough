"""Command line: ``dep-doctor review PATH``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import TextIO

import anyio
import httpx2
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKError, ResultMessage
from pydantic import ValidationError

from dep_doctor.config import Settings
from dep_doctor.contracts import Review
from dep_doctor.desk import Desk
from dep_doctor.keys import ApiKeyProvider, SettingsKeyProvider
from dep_doctor.pins import PinsUnreadable, find_upgrades
from dep_doctor.plain import ask_in_plain_text, build_plain_options
from dep_doctor.review import decide, print_review, review_problem
from dep_doctor.runner import AgentRunner, SdkRunner
from dep_doctor.sources import SourceError, Sources, WebSources
from dep_doctor.subagents import build_subagent_options, review_prompt
from dep_doctor.team import ClaudeTeam, build_team_options, review_in_python

SUPERVISORS = ("subagents", "tools", "python")
PLAIN = "plain"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dep-doctor", description="Review a Python project's outdated pins with a team."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    review = sub.add_parser("review", help="decide per pin: upgrade, change code first, or hold")
    review.add_argument("path", type=Path, help="project folder containing pyproject.toml")
    review.add_argument(
        "--supervisor",
        choices=(*SUPERVISORS, PLAIN),
        default="subagents",
        help="who leads: an agent with subagents, an agent with typed tools, or Python code. "
        "'plain' is step 1 of the post: one subagent, no contracts",
    )
    review.add_argument(
        "--dry-run", action="store_true", help="list the outdated pins without calling Claude"
    )
    return parser


async def run_agent(
    runner: AgentRunner, options: ClaudeAgentOptions, desk: Desk
) -> tuple[Review | None, float | None, str]:
    """Run an agent supervisor. Returns its review if there is a valid one, and the cost."""
    result: ResultMessage | None = None
    try:
        async for message in runner.run(review_prompt(desk), options):
            if isinstance(message, ResultMessage):
                result = message
    except ClaudeSDKError:
        result = None
    desk.close()
    if result is None:
        return None, None, "its process ended unexpectedly"
    cost = result.total_cost_usd or 0.0
    if result.is_error:
        return None, cost, result.subtype
    if result.structured_output is None:
        return None, cost, "it ended in plain text"
    try:
        review = Review.model_validate(result.structured_output)
    except ValidationError:
        return None, cost, "invalid review"
    problem = review_problem(review, desk)
    return (None, cost, problem) if problem else (review, cost, "")


async def run_review(
    args: argparse.Namespace,
    settings: Settings,
    key_provider: ApiKeyProvider,
    sources: Sources,
    runner: AgentRunner,
    out: TextIO,
) -> int:
    def say(line: str) -> None:
        print(line, file=out, flush=True)

    project_dir = args.path.resolve()
    try:
        text = (project_dir / "pyproject.toml").read_text(encoding="utf-8")
        upgrades = await find_upgrades(text, sources)
    except (OSError, UnicodeDecodeError, PinsUnreadable, SourceError) as exc:
        raise SystemExit(f"dep-doctor: can't list the outdated pins: {exc}") from exc
    for upgrade in upgrades:
        say(f"behind: {upgrade.package} {upgrade.pinned} -> {upgrade.target}")
    if args.dry_run or not upgrades:
        say(f"{len(upgrades)} outdated pin(s)")
        return 0

    if args.supervisor == PLAIN:
        options = build_plain_options(settings, key_provider, sources)
        for upgrade in upgrades:
            say(f"\n{upgrade.package}: {await ask_in_plain_text(runner, options, upgrade)}")
        return 0

    desk = Desk(project_dir, upgrades, say)
    team = ClaudeTeam(settings, key_provider, sources, runner)
    problem = ""
    review: Review | None
    cost: float | None
    if args.supervisor == "python":
        review, cost = await review_in_python(desk, team), 0.0
    else:
        options = (
            build_subagent_options(settings, key_provider, sources, desk)
            if args.supervisor == "subagents"
            else build_team_options(settings, key_provider, desk, team)
        )
        review, cost, problem = await run_agent(runner, options, desk)
    if review is None:
        say(f"\nThe supervisor gave no usable review ({problem}). From the reports on file:")
        review = decide(desk)
    print_review(review, desk, say)
    total = team.spent_usd + (settings.max_budget_usd if cost is None else cost)
    is_estimate = cost is None or team.is_estimate
    say(f"\ncost: {'at most ' if is_estimate else ''}${total:.4f}")
    return 1 if problem else 0


async def _main(args: argparse.Namespace, settings: Settings) -> int:
    async with httpx2.AsyncClient(timeout=20.0, follow_redirects=True) as http:
        return await run_review(
            args, settings, SettingsKeyProvider(settings), WebSources(http), SdkRunner(), sys.stdout
        )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = Settings()  # the one place configuration is read
    return anyio.run(partial(_main, args, settings))


if __name__ == "__main__":
    raise SystemExit(main())

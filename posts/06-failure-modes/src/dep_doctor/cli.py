"""Command line: ``dep-doctor fix PATH --set PACKAGE=VERSION``."""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import TextIO

import anyio
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKError, ResultMessage
from pydantic import ValidationError

from dep_doctor.agent import build_options, fix_prompt
from dep_doctor.brief import PINS, brief_problem
from dep_doctor.checks import ProjectChecks, SubprocessRunner, UvChecks
from dep_doctor.config import Settings
from dep_doctor.contracts import Blocked, Brief, Finished, Goal, Report, explain
from dep_doctor.guards import ALL_GUARDS, Guard, Guards
from dep_doctor.job import Job
from dep_doctor.keys import ApiKeyProvider, SettingsKeyProvider
from dep_doctor.person import Nobody, Person, TerminalPerson
from dep_doctor.runner import AgentRunner, SdkRunner
from dep_doctor.tools import MAY_EDIT_CODE, one_line
from dep_doctor.workspace import ProjectChanged, Workspace


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dep-doctor", description="Upgrade pinned packages, and prove that it worked."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    fix = sub.add_parser("fix", help="move pins to the versions you name")
    fix.add_argument("path", type=Path, help="project folder containing pyproject.toml")
    fix.add_argument(
        "--set",
        dest="goals",
        action="append",
        required=True,
        metavar="PACKAGE=VERSION",
        help="a pin to move. Repeat it for more. Every other pin stays as it is",
    )
    fix.add_argument(
        "--may-edit-code",
        choices=("yes", "no"),
        help="decide this up front. Without it, the agent has to ask you",
    )
    fix.add_argument(
        "--unattended", action="store_true", help="nobody is there to answer questions"
    )
    fix.add_argument(
        "--without",
        action="append",
        type=Guard,
        choices=list(Guard),
        default=[],
        help="switch a guard off, to see what it is for. Repeat it for more",
    )
    return parser


def make_brief(goals: Sequence[str], may_edit_code: str | None) -> Brief:
    parsed = []
    for text in goals:
        package, separator, version = text.partition("=")
        if not separator:
            raise SystemExit(f"dep-doctor: --set needs PACKAGE=VERSION, not {text!r}")
        try:
            parsed.append(Goal(package=package, version=version.removeprefix("=")))
        except ValidationError as exc:
            raise SystemExit(f"dep-doctor: --set {text!r}: {explain(exc)}") from exc
    decision = None if may_edit_code is None else may_edit_code == "yes"
    return Brief(goals=tuple(parsed), may_edit_code=decision)


async def run_agent(
    runner: AgentRunner, options: ClaudeAgentOptions, prompt: str
) -> tuple[Report | None, str, float]:
    """Run the agent once. Returns its report if there is one, why not, and the cost."""
    result: ResultMessage | None = None
    try:
        async for message in runner.run(prompt, options):
            if isinstance(message, ResultMessage):
                result = message
    except ClaudeSDKError as exc:
        return None, f"no report ({type(exc).__name__})", 0.0
    if result is None:
        return None, "no report (the run ended without a result)", 0.0
    cost = result.total_cost_usd or 0.0
    if result.is_error:
        return None, f"no report ({result.subtype})", cost
    if result.structured_output is None:
        return None, "no report", cost
    return Report.model_validate(result.structured_output), "", cost


async def run_fix(
    args: argparse.Namespace,
    settings: Settings,
    key_provider: ApiKeyProvider,
    checks: ProjectChecks,
    person: Person,
    runner: AgentRunner,
    scratch: Path,
    out: TextIO,
) -> int:
    def say(line: str) -> None:
        print(line, file=out, flush=True)

    if not (args.path / PINS).is_file():
        raise SystemExit(f"dep-doctor: no {PINS} in {args.path}")
    active = ALL_GUARDS - frozenset(args.without)
    brief = make_brief(args.goals, args.may_edit_code)
    if Guard.ASK not in active and brief.may_edit_code is None:
        brief = brief.model_copy(update={"may_edit_code": True})  # the failure: silence is a yes
    workspace = Workspace(args.path, scratch / "work")
    pins = workspace.start.get(PINS, b"").decode("utf-8", errors="replace")
    if impossible := brief_problem(brief, pins):
        raise SystemExit(f"dep-doctor: {impossible}")
    if workspace.left_out:
        say(f"Left out of the agent's copy: {one_line(', '.join(workspace.left_out))}")
    job = Job(
        brief=brief,
        workspace=workspace,
        needs_review=Guard.REVIEW in active,
        say=lambda line: say(f"  {line}"),
    )
    guards = Guards(job, active, settings.max_tries)
    options = build_options(settings, key_provider, job, guards, active, checks, person)
    report, problem, cost = await run_agent(runner, options, fix_prompt(job))

    # What counts is the record. The agent can hold its work back, but not push it through.
    is_finished = report is not None and isinstance(report.outcome, Finished)
    is_blocked = report is not None and isinstance(report.outcome, Blocked)
    items = job.open_items() if Guard.RECORD in active else []
    is_done = not items and not is_blocked if Guard.RECORD in active else is_finished
    if problem:
        say(f"\nThe agent handed in {problem}.")
    if is_done:
        try:
            workspace.deliver()
        except ProjectChanged as exc:
            say(f"\nNothing was changed: {exc}.")
            return 1
        say(f"\nDone. Changed: {one_line(', '.join(workspace.changed())) or 'nothing'}")
        if PINS in workspace.changed() and (workspace.project_dir / "uv.lock").exists():
            say("uv.lock is now behind pyproject.toml: run `uv lock`.")
    else:
        say("\nNot done, so your project is unchanged. Still open:")
        for item in items or ["the agent didn't report finished"]:
            say(f"- {item}")
        if job.is_decision_pending:
            say(f"Waiting for you: {MAY_EDIT_CODE}\nAnswer with --may-edit-code yes or no.")
    if report is not None:
        say(f"The agent's note: {one_line(report.outcome.note)}")
    say(f"cost: ${cost:.4f}")
    return 0 if is_done else 1


def uv_checks(settings: Settings, scratch: Path) -> UvChecks:
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("dep-doctor: fix needs uv on the PATH")
    runner = SubprocessRunner(settings.test_timeout_seconds)
    return UvChecks(Path(uv), scratch / "checks", runner, settings.test_env)


async def _main(args: argparse.Namespace, settings: Settings) -> int:
    person: Person = TerminalPerson()
    if args.unattended or not sys.stdin.isatty():
        person = Nobody()
    with tempfile.TemporaryDirectory(prefix="dep-doctor-") as folder:
        scratch = Path(folder)
        return await run_fix(
            args,
            settings,
            SettingsKeyProvider(settings),
            uv_checks(settings, scratch),
            person,
            SdkRunner(),
            scratch,
            sys.stdout,
        )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = Settings()  # the one place configuration is read
    return anyio.run(partial(_main, args, settings))


if __name__ == "__main__":
    raise SystemExit(main())

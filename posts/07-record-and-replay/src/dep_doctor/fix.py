"""One fixing run from start to end: brief, copy, agent, and what is done with the result."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKError, Message, ResultMessage
from pydantic import ValidationError

from dep_doctor.agent import build_options, fix_prompt
from dep_doctor.brief import PINS, brief_problem
from dep_doctor.checks import ProjectChecks
from dep_doctor.config import Settings
from dep_doctor.contracts import Blocked, Brief, Finished, Goal, Report, explain
from dep_doctor.guards import ALL_GUARDS, Guard, Guards
from dep_doctor.job import Job, no_record
from dep_doctor.keys import ApiKeyProvider
from dep_doctor.person import Person
from dep_doctor.runner import AgentRunner
from dep_doctor.tools import MAY_EDIT_CODE, one_line
from dep_doctor.workspace import ProjectChanged, Workspace
from runlog.recorder import Recorder

RUN_SETTINGS = (
    "model",
    "reviewer_model",
    "max_turns",
    "reviewer_max_turns",
    "max_tries",
    "max_budget_usd",
)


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


def make_manifest(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    """What it takes to start this run again. No secrets, and no paths."""
    return {
        "args": {
            "goals": args.goals,
            "may_edit_code": args.may_edit_code,
            "without": [str(guard) for guard in args.without],
            "observe": args.observe,
        },
        "settings": settings.model_dump(mode="json", include=set(RUN_SETTINGS)),
        "project": args.path.resolve().name,
    }


async def run_agent(
    runner: AgentRunner,
    options: ClaudeAgentOptions,
    prompt: str,
    see: Callable[[Message], None] = lambda message: None,
) -> tuple[Report | None, str, float, str | None]:
    """Run the agent once. Returns its report if there is one, why not, the cost, and the
    exception if the run ended without any result."""
    result: ResultMessage | None = None
    try:
        async for message in runner.run(prompt, options):
            see(message)
            if isinstance(message, ResultMessage):
                result = message
    except ClaudeSDKError as exc:
        if result is None:
            return None, f"no report ({type(exc).__name__})", 0.0, type(exc).__name__
    if result is None:
        return None, "no report (the run ended without a result)", 0.0, "no result"
    cost = result.total_cost_usd or 0.0
    if result.is_error:
        status = result.api_error_status
        why = f"HTTP {status} from the model API" if status else result.subtype
        return None, f"no report ({why})", cost, None
    if result.structured_output is None:
        return None, "no report", cost, None
    return Report.model_validate(result.structured_output), "", cost, None


def check_runs_dir(runs_dir: Path, project: Path) -> None:
    """A record grows during the run, so inside the project it would count as an edit."""
    if runs_dir.resolve().is_relative_to(project.resolve()):
        raise SystemExit(f"dep-doctor: keep the records outside the project, not in {runs_dir}")


async def run_fix(
    args: argparse.Namespace,
    settings: Settings,
    key_provider: ApiKeyProvider,
    checks: ProjectChecks,
    person: Person,
    runner: AgentRunner,
    scratch: Path,
    out: TextIO,
    recorder: Recorder | None = None,
) -> int:
    """Run the job. Whatever happens, the record is closed and cleaned."""
    try:
        return await _run_fix(
            args, settings, key_provider, checks, person, runner, scratch, out, recorder
        )
    finally:
        if recorder is not None:
            recorder.close()


async def _run_fix(
    args: argparse.Namespace,
    settings: Settings,
    key_provider: ApiKeyProvider,
    checks: ProjectChecks,
    person: Person,
    runner: AgentRunner,
    scratch: Path,
    out: TextIO,
    recorder: Recorder | None,
) -> int:
    def say(line: str) -> None:
        print(line, file=out, flush=True)

    if not (args.path / PINS).is_file():
        raise SystemExit(f"dep-doctor: no {PINS} in {args.path}")
    active = ALL_GUARDS - frozenset(args.without)
    brief = make_brief(args.goals, args.may_edit_code)
    is_decision_assumed = Guard.ASK not in active and brief.may_edit_code is None
    if is_decision_assumed:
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
        is_decision_assumed=is_decision_assumed,
        fact=recorder.fact if recorder else no_record,
    )
    guards = Guards(job, active, settings.max_tries, is_observing=args.observe)
    trace_id = recorder.run_id if recorder else None
    options = build_options(settings, key_provider, job, guards, active, checks, person, trace_id)
    if recorder is None:
        report, problem, cost, crash = await run_agent(runner, options, fix_prompt(job))
    else:
        manifest = make_manifest(args, settings)
        recorder.start(manifest, str(workspace.root), job)
        options = recorder.wrap(options)
        report, problem, cost, crash = await run_agent(
            runner, options, fix_prompt(job), recorder.see
        )

    # What counts is the record. The agent can hold its work back, but not push it through.
    is_finished = report is not None and isinstance(report.outcome, Finished)
    is_blocked = report is not None and isinstance(report.outcome, Blocked)
    has_say = Guard.RECORD in active and not args.observe  # does the record decide?
    items = job.open_items() if has_say else []
    is_done = not items and not is_blocked if has_say else is_finished
    is_replay = recorder is not None and recorder.purpose == "replay"
    if is_replay and "HTTP 403" in problem:  # that is how the replay server says "no further"
        problem = "no report (the replay ends here)"
    if problem:
        say(f"\nThe agent handed in {problem}.")
    conflict: ProjectChanged | None = None
    if is_done and not args.observe:  # watching must never change anything
        try:
            workspace.deliver()
        except ProjectChanged as exc:
            conflict = exc
    if recorder is not None:
        recorder.fact("goals_unmet", goals=job.unmet())
        recorder.finish(
            report=report.model_dump() if report else None,
            is_delivered=is_done and conflict is None and not args.observe,
            crash=crash,
        )
    if conflict is not None:
        say(f"\nNothing was changed: {conflict}.")
        return 1
    if is_done and args.observe:
        names = one_line(", ".join(workspace.changed())) or "nothing"
        say(f"\nOnly observed, so your project is unchanged. This would have changed: {names}")
    elif is_done:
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
    if is_replay:
        say(f"cost: nothing. The recorded run cost ${cost:.4f}")  # the CLI adds up old numbers
    else:
        say(f"cost: ${cost:.4f}")
    return 0 if is_done else 1

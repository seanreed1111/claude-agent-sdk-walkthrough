"""Command line: ``dep-doctor audit PATH``, ``chat PATH`` and ``fix PATH``."""

from __future__ import annotations

import argparse
import dataclasses
import json
import shutil
import signal
import sys
import tempfile
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import TextIO

import anyio
import httpx2
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from dep_doctor.agent import AuditFailed, audit
from dep_doctor.chat import chat
from dep_doctor.checks import CheckLog, ProjectChecks, SubprocessRunner, UvChecks
from dep_doctor.config import Settings
from dep_doctor.fix_options import build_fix_options
from dep_doctor.fixer import Connect, FixResult, fix
from dep_doctor.gate import Gate
from dep_doctor.keys import ApiKeyProvider, SettingsKeyProvider
from dep_doctor.models import AuditReport
from dep_doctor.options import build_options, describe_options
from dep_doctor.pins import PinsUnreadable
from dep_doctor.plan import UpgradePlan, make_plan
from dep_doctor.prompts import AUDIT_PROMPT, FOLLOW_UP
from dep_doctor.pypi import PackageIndex, PyPIIndex
from dep_doctor.runner import AgentRunner, SdkRunner


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dep-doctor", description="Audit a Python project's pinned dependencies."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    audit = sub.add_parser("audit", help="one-shot audit with query()")
    audit.add_argument("path", type=Path, help="project folder containing pyproject.toml")
    audit.add_argument(
        "--json", type=Path, dest="json_path", help="also write the report as JSON to this file"
    )
    audit.add_argument(
        "--print-options",
        action="store_true",
        help="print the agent options and exit without calling Claude",
    )

    chat_cmd = sub.add_parser("chat", help="audit, then follow-up questions with ClaudeSDKClient")
    chat_cmd.add_argument("path", type=Path, help="project folder containing pyproject.toml")
    chat_cmd.add_argument(
        "--follow-up",
        action="append",
        dest="follow_ups",
        help="question to ask after the audit (repeatable)",
    )

    fix_cmd = sub.add_parser("fix", help="raise the pins an audit report flagged")
    fix_cmd.add_argument("path", type=Path, help="project folder containing pyproject.toml")
    fix_cmd.add_argument(
        "--report", type=Path, required=True, help="the file `dep-doctor audit --json` wrote"
    )
    fix_cmd.add_argument(
        "--dry-run", action="store_true", help="print the upgrade plan without calling Claude"
    )
    fix_cmd.add_argument(
        "--trust-project-code",
        action="store_true",
        help="required to fix: the project's tests run on this machine, as you",
    )
    return parser


def _editable_pyproject(project_dir: Path) -> Path:
    target = project_dir / "pyproject.toml"
    if target.is_symlink():
        raise SystemExit("dep-doctor: pyproject.toml is a symlink; a rewind would skip it")
    return target


def _project_dir(path: Path) -> Path:
    project_dir = path.resolve()
    if not (project_dir / "pyproject.toml").is_file():
        raise SystemExit(f"dep-doctor: no pyproject.toml in {project_dir}")
    return project_dir


async def run_audit(
    args: argparse.Namespace,
    settings: Settings,
    key_provider: ApiKeyProvider,
    index: PackageIndex,
    runner: AgentRunner,
    out: TextIO,
) -> int:
    options = build_options(settings, _project_dir(args.path), key_provider, index)
    if args.print_options:
        print(json.dumps(describe_options(options), indent=2), file=out)
        return 0
    try:
        report = await audit(runner, options, AUDIT_PROMPT, out)
    except AuditFailed as exc:
        print(f"dep-doctor: {exc}", file=sys.stderr)
        return 1
    print_report(report, out)
    if args.json_path is not None:
        args.json_path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return 0


def print_report(report: AuditReport, out: TextIO) -> None:
    """A plain-text table of the validated report."""
    print(f"\nAudit of {report.project}", file=out)
    header = f"{'package':<14} {'pinned':<10} {'latest':<10} {'severity':<9} advisories"
    print(header, file=out)
    print("-" * len(header), file=out)
    for f in report.findings:
        print(
            f"{f.name:<14} {f.pinned:<10} {f.latest or '?':<10} {f.severity:<9} "
            f"{', '.join(f.advisories) or '-'}",
            file=out,
        )
    print(f"\n{report.summary}", file=out)


async def run_chat(args: argparse.Namespace, options: ClaudeAgentOptions, out: TextIO) -> int:
    follow_ups = args.follow_ups or [FOLLOW_UP]
    try:
        async with ClaudeSDKClient(options=options) as client:
            await chat(client, AUDIT_PROMPT, follow_ups, out)
    except AuditFailed as exc:
        print(f"dep-doctor: {exc}", file=sys.stderr)
        return 1
    return 0


def _load_report(path: Path) -> AuditReport:
    try:
        return AuditReport.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # a ValidationError is a ValueError
        raise SystemExit(f"dep-doctor: can't use the report {path}: {exc}") from exc


def _treat_like_ctrl_c(*signals: signal.Signals) -> None:
    """Make `kill` and a closed terminal cancel the run, so that it rolls back.

    By default they end Python on the spot. asyncio's own Ctrl-C handler cancels the main
    task instead, so this reuses it. Call it from inside the event loop.
    """
    for number in signals:
        signal.signal(number, signal.getsignal(signal.SIGINT))


def _uv_checks(settings: Settings, scratch: Path) -> UvChecks:
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("dep-doctor: fix needs uv on the PATH")
    runner = SubprocessRunner(settings.fix_check_timeout_seconds)
    return UvChecks(Path(uv), scratch, runner, settings.fix_check_env)


async def run_fix(
    args: argparse.Namespace,
    settings: Settings,
    key_provider: ApiKeyProvider,
    index: PackageIndex,
    checks: ProjectChecks,
    connect: Connect,
    out: TextIO,
) -> int:
    project_dir = _project_dir(args.path)
    report = _load_report(args.report)
    try:
        pyproject = _editable_pyproject(project_dir).read_text(encoding="utf-8")
        plan = await make_plan(report, pyproject, index)
    except (PinsUnreadable, UnicodeDecodeError) as exc:
        raise SystemExit(f"dep-doctor: can't read pyproject.toml: {exc}") from exc
    print_plan(plan, out)
    if args.dry_run or not plan.upgrades:
        return 0
    if not args.trust_project_code:
        raise SystemExit(
            "dep-doctor: fix runs the project's tests, so its code and its dependencies' "
            "code run on this machine with your permissions. If you trust them, or this is "
            "a throwaway container, add --trust-project-code."
        )
    log = CheckLog()
    gate = Gate(project_dir, checks, log)
    options = build_fix_options(settings, project_dir, key_provider, plan, checks, log, gate)
    result = await fix(connect, options, project_dir, plan, gate, out)
    print_fix_result(result, out)
    if result.changes and (project_dir / "uv.lock").exists():
        print("\nuv.lock is now behind pyproject.toml: run `uv lock`.", file=out)
    return 0 if result.is_ok else 1


def print_plan(plan: UpgradePlan, out: TextIO) -> None:
    print("Upgrade plan", file=out)
    for u in plan.upgrades:
        print(f"  {u.name:<14} {u.pinned} -> up to {u.ceiling}  ({u.severity})", file=out)
    for line in plan.skipped:
        print(f"  skipped {line}", file=out)
    if not plan.upgrades:
        print("  nothing to upgrade", file=out)


def print_fix_result(result: FixResult, out: TextIO) -> None:
    print(f"\n{result.headline}", file=out)
    for name, old, new in result.changes:
        print(f"  {name:<14} {old} -> {new}", file=out)
    if result.behind:
        print("\nStill behind the latest release:", file=out)
        for line in result.behind:
            print(f"  {line}", file=out)


async def _main(args: argparse.Namespace, settings: Settings) -> int:
    key_provider = SettingsKeyProvider(settings)
    # One HTTP client for the whole run, shared by every PyPI lookup.
    async with httpx2.AsyncClient(timeout=10.0) as http:
        index = PyPIIndex(http)
        if args.command == "audit":
            return await run_audit(args, settings, key_provider, index, SdkRunner(), sys.stdout)
        if args.command == "fix":
            _treat_like_ctrl_c(signal.SIGTERM, signal.SIGHUP)
            with tempfile.TemporaryDirectory(prefix="dep-doctor-") as scratch:
                checks = _uv_checks(settings, Path(scratch))
                return await run_fix(
                    args, settings, key_provider, index, checks, ClaudeSDKClient, sys.stdout
                )
        options = build_options(settings, _project_dir(args.path), key_provider, index)
        # A conversation answers in prose, so drop the report schema for chat.
        options = dataclasses.replace(options, output_format=None)
        return await run_chat(args, options, sys.stdout)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = Settings()  # the one place configuration is read
    return anyio.run(partial(_main, args, settings))


if __name__ == "__main__":
    raise SystemExit(main())

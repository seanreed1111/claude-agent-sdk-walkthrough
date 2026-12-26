"""Command line: ``dep-doctor audit PATH`` and ``dep-doctor chat PATH``."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import TextIO

import anyio
import httpx2
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from dep_doctor.agent import AuditFailed, audit
from dep_doctor.chat import chat
from dep_doctor.config import Settings
from dep_doctor.keys import ApiKeyProvider, SettingsKeyProvider
from dep_doctor.models import AuditReport
from dep_doctor.options import build_options, describe_options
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
    return parser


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


async def _main(args: argparse.Namespace, settings: Settings) -> int:
    key_provider = SettingsKeyProvider(settings)
    # One HTTP client for the whole run, shared by every PyPI lookup.
    async with httpx2.AsyncClient(timeout=10.0) as http:
        index = PyPIIndex(http)
        if args.command == "audit":
            return await run_audit(args, settings, key_provider, index, SdkRunner(), sys.stdout)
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

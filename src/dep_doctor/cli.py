"""Command line: ``dep-doctor audit PATH`` and ``dep-doctor chat PATH``."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import TextIO

import anyio
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from dep_doctor.agent import AuditFailed, audit_once
from dep_doctor.chat import chat
from dep_doctor.config import Settings
from dep_doctor.keys import ApiKeyProvider, SettingsKeyProvider
from dep_doctor.options import build_options, describe_options
from dep_doctor.prompts import FOLLOW_UP, audit_prompt
from dep_doctor.runner import AgentRunner, SdkRunner


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dep-doctor", description="Audit a Python project's pinned dependencies."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    audit = sub.add_parser("audit", help="one-shot audit with query()")
    audit.add_argument("path", type=Path, help="project folder containing pyproject.toml")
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


def _read_pyproject(project_dir: Path) -> str:
    pyproject = project_dir / "pyproject.toml"
    if not pyproject.is_file():
        raise SystemExit(f"dep-doctor: no pyproject.toml in {project_dir}")
    return pyproject.read_text(encoding="utf-8")


async def run_audit(
    args: argparse.Namespace,
    settings: Settings,
    key_provider: ApiKeyProvider,
    runner: AgentRunner,
    out: TextIO,
) -> int:
    options = build_options(settings, key_provider)
    if args.print_options:
        print(json.dumps(describe_options(options), indent=2), file=out)
        return 0
    prompt = audit_prompt(_read_pyproject(args.path))
    try:
        await audit_once(runner, options, prompt, out)
    except AuditFailed as exc:
        print(f"dep-doctor: {exc}", file=sys.stderr)
        return 1
    return 0


async def run_chat(args: argparse.Namespace, options: ClaudeAgentOptions, out: TextIO) -> int:
    prompt = audit_prompt(_read_pyproject(args.path))
    follow_ups = args.follow_ups or [FOLLOW_UP]
    try:
        async with ClaudeSDKClient(options=options) as client:
            await chat(client, prompt, follow_ups, out)
    except AuditFailed as exc:
        print(f"dep-doctor: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = Settings()  # the one place configuration is read
    key_provider = SettingsKeyProvider(settings)
    if args.command == "audit":
        return anyio.run(partial(run_audit, args, settings, key_provider, SdkRunner(), sys.stdout))
    options = build_options(settings, key_provider)
    return anyio.run(partial(run_chat, args, options, sys.stdout))


if __name__ == "__main__":
    raise SystemExit(main())

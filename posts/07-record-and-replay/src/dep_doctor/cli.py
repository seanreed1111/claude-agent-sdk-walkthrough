"""Command line: ``dep-doctor fix PATH --set PACKAGE=VERSION``."""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path

import anyio

from dep_doctor.again import (
    close_dead_runs,
    files_at,
    known_secrets,
    open_run,
    play,
    read_in,
    write_files,
)
from dep_doctor.checks import SubprocessRunner, UvChecks
from dep_doctor.config import Settings
from dep_doctor.failures import PROBLEMS, RULES
from dep_doctor.fix import check_runs_dir, run_fix
from dep_doctor.guards import Guard
from dep_doctor.keys import SettingsKeyProvider
from dep_doctor.person import Nobody, Person, TerminalPerson
from dep_doctor.runner import SdkRunner
from runlog.errors import ErrorLog, JsonErrorLog, error_line
from runlog.events import Finding
from runlog.recorder import Recorder, new_run_id
from runlog.replay import NotReplayable
from runlog.rules import find
from runlog.show import timeline
from runlog.store import FolderRunLog, delete_old
from runlog.store import keep as keep_run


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
    fix.add_argument(
        "--observe",
        action="store_true",
        help="let the guards only write down what they would refuse. For test projects",
    )
    runs = sub.add_parser("runs", help="look at recorded runs, or play one again")
    actions = runs.add_subparsers(dest="action", required=True)

    def action(name: str, text: str) -> argparse.ArgumentParser:
        added = actions.add_parser(name, help=text)
        added.add_argument("run", help="the run's id, or its first letters")
        return added

    action("show", "print what happened, step by step")
    action("check", "look for known failures again, with today's rules")
    files = action("files", "write the files as they were after one step")
    files.add_argument("--at", type=int, required=True, metavar="STEP")
    files.add_argument("--into", type=Path, required=True, metavar="NEW_FOLDER")
    keep = action("keep", "copy a record, so that it can become a test")
    keep.add_argument("--into", type=Path, required=True, metavar="NEW_FOLDER")
    replay = action("replay", "run it again with the recorded model answers. Needs no key")
    fork = action("fork", "replay up to one answer, then ask the live model. Costs money")
    fork.add_argument("--at", required=True, metavar="CONVERSATION:ANSWER")
    for command in (replay, fork):
        command.add_argument(
            "--enforce", action="store_true", help="with guards that refuse, not only observe"
        )
        command.add_argument(
            "--accept",
            action="append",
            choices=("settings", "system", "tools", "notes"),
            default=[],
            help="play on although this part of the request has changed",
        )
    return parser


def uv_checks(settings: Settings, scratch: Path) -> UvChecks:
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("dep-doctor: fix needs uv on the PATH")
    runner = SubprocessRunner(settings.test_timeout_seconds)
    return UvChecks(Path(uv), scratch / "checks", runner, settings.test_env)


def make_recorder(settings: Settings, project: Path, say: Callable[[str], None]) -> Recorder:
    """A recorder whose findings become error lines, in a file and on the screen."""
    check_runs_dir(settings.runs_dir, project)
    for name in delete_old(settings.runs_dir, settings.delete_runs_after_days):
        say(f"Deleted the old record {name[:8]}")
    errors: ErrorLog = JsonErrorLog(settings.runs_dir / "errors.jsonl")

    def report(found: Finding, run_id: str, session_id: str | None) -> None:
        line = error_line(found, PROBLEMS, run_id, session_id, "dep-doctor")
        errors.write(line)
        say(f"  !! {line.code}: {line.message}\n     {line.hint}\n     {line.replay}")

    redactor = known_secrets(settings)
    for dead_id, (session_id, found) in close_dead_runs(settings.runs_dir, redactor).items():
        report(found, dead_id, session_id)
    run_id = new_run_id()
    say(f"Recording run {run_id[:8]}")
    recorder = Recorder(
        FolderRunLog(settings.runs_dir / run_id),
        run_id,
        redactor,
        RULES,
        on_finding=lambda found: report(found, run_id, recorder.session_id),
    )
    return recorder


async def _main(args: argparse.Namespace, settings: Settings) -> int:
    settings = settings.model_copy(update={"runs_dir": settings.runs_dir.expanduser()})
    if args.command == "runs":
        return await run_action(args, settings, print)
    person: Person = TerminalPerson()
    if args.unattended or not sys.stdin.isatty():
        person = Nobody()
    recorder = make_recorder(settings, args.path, print) if settings.records_runs else None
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
            recorder,
        )


async def run_action(
    args: argparse.Namespace, settings: Settings, say: Callable[[str], None]
) -> int:
    try:
        log = open_run(settings.runs_dir, args.run)
        events = log.events()
        match args.action:
            case "show":
                say("\n".join(timeline(events)))
            case "check":
                found = find([e for e in events if not isinstance(e, Finding)], RULES)
                say("\n".join(f"{f.code}: {f.message}" for f in found) or "nothing found")
                return 1 if found else 0
            case "files":
                args.into.mkdir(parents=True)  # never into a folder that is there already
                write_files(files_at(events, log, args.at), args.into)
                say(f"The files after step {args.at} are in {args.into}")
            case "keep":
                read_in(log, known_secrets(settings))
                keep_run(log, args.into)
                say(f"Kept in {args.into}. Read it before you commit it.")
            case _:
                return await play_again(args, settings, log, say)
    except (NotReplayable, ValueError, OSError) as exc:
        raise SystemExit(f"dep-doctor: {exc}") from exc
    return 0


async def play_again(
    args: argparse.Namespace, settings: Settings, log: FolderRunLog, say: Callable[[str], None]
) -> int:
    live_from = None
    if args.action == "fork":
        conversation, _, position = args.at.partition(":")
        live_from = (int(conversation), int(position))
    with tempfile.TemporaryDirectory(prefix="dep-doctor-") as folder:
        again = await play(
            log,
            settings,
            Path(folder),
            sys.stdout,
            enforce=args.enforce,
            live_from=live_from,
            live_checks=uv_checks(settings, Path(folder)) if live_from else None,
            live_person=TerminalPerson() if live_from else None,
            accepted=frozenset(args.accept),
        )
    say(again.summary())
    return 0 if again.is_same or live_from else 1


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = Settings()  # the one place configuration is read
    return anyio.run(partial(_main, args, settings))


if __name__ == "__main__":
    raise SystemExit(main())

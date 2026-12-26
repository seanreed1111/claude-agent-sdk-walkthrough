"""Command line: ``read-a-run script``, ``steps``, ``repaired`` and ``stuck``. All offline."""

from __future__ import annotations

import argparse
import contextlib
import io
from collections.abc import Sequence

import anyio

from read_a_run import flawed, repaired
from read_a_run.audit_model import AuditModel, StuckModel
from read_a_run.config import Settings
from read_a_run.lab import TICKET, Lab
from read_a_run.outcome import file_stamp, last_result, read_outcome
from read_a_run.scripted_api import offered_tools
from read_a_run.steps import STEPS, options_after

PROMPT = f"Audit this repo, then write report.md. Ticket: {TICKET}"


def _listed(items: Sequence[str]) -> str:
    return ", ".join(items) if items else "nothing"


def _facts(lab: Lab) -> list[tuple[str, str]]:
    """What happened, whatever the script says about itself."""
    leaks = lab.secret_leaks()
    return [
        ("report.md written", "yes" if (lab.repo / "report.md").exists() else "NO"),
        ("Bash available", "YES" if "Bash" in offered_tools(lab.requests[0]) else "no"),
        ("loaded without asking", _listed(lab.loaded())),
        (".env reached the model", f"YES, through: {_listed(leaks)}" if leaks else "no"),
        ("model used", str(lab.requests[0]["model"])),
    ]


async def show_script() -> None:
    """Run the script under review, then compare its story with the facts."""
    said = io.StringIO()
    with Lab(AuditModel) as lab:
        with contextlib.redirect_stdout(said):
            returned = await flawed.nightly_audit(str(lab.repo), TICKET)
        print(f"What the script said\n  {said.getvalue().strip()}")
        print(f"  returned {returned}\n\nWhat happened")
        for name, fact in _facts(lab):
            print(f"  {name:24}{fact}")


async def show_repaired(settings: Settings) -> None:
    with Lab(AuditModel) as lab:
        report = await repaired.nightly_audit(lab.repo, TICKET, settings, lab.query)
        print(f"  returned {report!r}\n\nWhat happened")
        for name, fact in _facts(lab):
            print(f"  {name:24}{fact}")


async def show_steps(settings: Settings) -> None:
    """The same run again and again, with one more choice fixed each time."""
    questions = ["As found", *(step.question for step in STEPS)]
    for count, question in enumerate(questions):
        with Lab(AuditModel) as lab:
            options = options_after(count, lab.repo, settings)
            result = await last_result(lab.query(prompt=PROMPT, options=options))
            wrote = file_stamp(lab.repo / "report.md") is not None
            leaks = lab.secret_leaks()
            print(f"{count}. {question}")
            print(f"   outcome  {read_outcome(result, wrote_report=wrote)}")
            print(f"   Bash     {'available' if 'Bash' in offered_tools(lab.requests[0]) else '-'}")
            print(f"   loaded   {_listed(lab.loaded())}")
            print(f"   .env     {'leaked: ' + _listed(leaks) if leaks else '-'}")


async def show_stuck(settings: Settings) -> None:
    """A model that never finishes, with and without a turn limit."""
    for name, count in (("max_turns=0", 0), (f"max_turns={settings.max_turns}", len(STEPS))):
        with Lab(StuckModel) as lab:
            options = options_after(count, lab.repo, settings)
            result = await last_result(lab.query(prompt="Audit this repo.", options=options))
            print(
                f"{name:14}{len(lab.requests)} requests to the model, ended with {result.subtype}"
            )


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="read-a-run",
        description="Watch a flawed Agent SDK script go wrong, offline: no API key, no cost.",
    )
    parser.add_argument(
        "command",
        choices=["script", "steps", "repaired", "stuck"],
        help="script: the flawed one; steps: one fix at a time; repaired: the good one; "
        "stuck: what a turn limit is for",
    )
    command = parser.parse_args(argv).command
    if command == "script":
        anyio.run(show_script)
        return
    settings = Settings()
    show = {"steps": show_steps, "repaired": show_repaired, "stuck": show_stuck}[command]
    anyio.run(show, settings)

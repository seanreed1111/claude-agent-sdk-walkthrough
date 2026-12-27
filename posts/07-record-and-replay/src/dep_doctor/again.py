"""Plays a recorded run again, on a project rebuilt from the record.

The project you ran it on is never touched: the files come from the record and go to a
temporary folder. The project's tests and the owner's answers come from the record too, since
both can cost time, change with the day, or need a person.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from pathlib import Path
from typing import TextIO

from claude_agent_sdk import ClaudeAgentOptions, Message
from pydantic import SecretStr

from dep_doctor.checks import CheckResult, ProjectChecks
from dep_doctor.config import Settings
from dep_doctor.failures import RULES
from dep_doctor.fix import run_fix
from dep_doctor.guards import Guard
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.person import Person
from dep_doctor.runner import AgentRunner, SdkRunner
from dep_doctor.workspace import Workspace, fingerprint
from runlog.calls import ingest
from runlog.compare import first_difference
from runlog.events import (
    AnyEvent,
    Checkpoint,
    Fact,
    Finding,
    RunEnded,
    RunStarted,
    ToolFinished,
)
from runlog.recorder import Recorder, new_run_id
from runlog.redact import Redactor
from runlog.replay import NotReplayable, ReplayServer
from runlog.rules import finding
from runlog.store import RUN_ID, FolderRunLog, RunLog

NO_KEY = SecretStr("sk-ant-replay-FAKEFAKEFAKE")  # the CLI won't start a request without one

# Each has a CLAUDE_CODE_USE_ switch in the CLI, and would ignore the replay server.
OTHER_PROVIDERS = (
    "BEDROCK",
    "VERTEX",
    "FOUNDRY",
    "MANTLE",
    "ANTHROPIC_AWS",
    "ANTHROPIC_GOOGLE_CLOUD",
    "GATEWAY",
)


def known_secrets(settings: Settings) -> Redactor:
    """Everything secret that this program holds itself."""
    key = [settings.anthropic_api_key] if settings.anthropic_api_key else []
    return Redactor([*key, *map(SecretStr, settings.test_env.values())])


def open_run(runs: Path, name: str) -> FolderRunLog:
    matches = sorted(p for p in runs.glob(f"{name}*") if (p / "events.jsonl").is_file())
    if not name or len(matches) != 1:
        raise ValueError(f"{len(matches)} runs in {runs} start with {name!r}")
    return FolderRunLog(matches[0])


def read_in(log: FolderRunLog, redactor: Redactor) -> None:
    """Finish the record of a program that died before it could do so itself."""
    if log.is_being_written():
        raise NotReplayable("this run is still going on")
    ingest(log, redactor)


def close_dead_runs(runs: Path, redactor: Redactor) -> dict[str, tuple[str | None, Finding]]:
    """Finish the records of runs whose program was killed or cancelled, or broke by itself.

    Returns the session and the finding of each. The session is what the SDK can resume.
    """
    closed: dict[str, tuple[str | None, Finding]] = {}
    for path in sorted(runs.glob("*/events.jsonl")):
        log = FolderRunLog(path.parent)
        if not RUN_ID.fullmatch(path.parent.name) or log.is_being_written():
            continue
        events = log.events()
        if not events or any(
            isinstance(e, RunEnded) or (isinstance(e, Finding) and e.code == "RUN_CUT_OFF")
            for e in events
        ):
            continue
        ingest(log, redactor)
        log.drop_cut_line()
        cut = finding("RUN_CUT_OFF", None, "the program ended before the run did", events[-1])
        cut = cut.model_copy(update={"seq": events[-1].seq + 1, "agent": None})
        log.append(cut)
        sessions = [e.session_id for e in events if isinstance(e, Checkpoint)]
        closed[path.parent.name] = (sessions[-1] if sessions else None, cut)
    return closed


def files_at(events: Sequence[AnyEvent], log: RunLog, step: int) -> dict[str, bytes]:
    """The files as they were after this step."""
    blobs: dict[str, str] = {}
    for event in events:
        if event.seq > step:
            break
        if isinstance(event, RunStarted):
            blobs = event.files
        elif isinstance(event, ToolFinished) and event.files is not None:
            blobs = json.loads(log.get(event.files))
    return {name: log.get(b).encode("utf-8", "surrogateescape") for name, b in blobs.items()}


def write_files(files: Mapping[str, bytes], folder: Path) -> None:
    for name, data in files.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


class RecordedChecks:
    """``ProjectChecks`` that repeats the recorded result for exactly these files."""

    def __init__(
        self,
        facts: Sequence[Fact],
        live: ProjectChecks | None = None,
        has_gone_live: Callable[[], bool] = lambda: False,
    ) -> None:
        self._live = live
        self._has_gone_live = has_gone_live
        self._results: defaultdict[str, deque[CheckResult]] = defaultdict(deque)
        for fact in facts:
            if fact.name == "tests_ran":
                result = CheckResult(fact.data["ok"], fact.data["output"])
                self._results[fact.data["version"]].append(result)

    async def run_tests(self, project_dir: Path) -> CheckResult:
        results = self._results[fingerprint(project_dir)]
        if results and not self._has_gone_live():
            return results.popleft()  # the same files can pass once and fail the next time
        if self._live is None:
            raise NotReplayable("no recorded test run for these files")
        return await self._live.run_tests(project_dir)


class RecordedPerson:
    """``Person`` that gives the recorded answers in their order."""

    def __init__(
        self,
        facts: Sequence[Fact],
        live: Person | None = None,
        has_gone_live: Callable[[], bool] = lambda: False,
    ) -> None:
        self._live = live
        self._has_gone_live = has_gone_live
        self._answers = deque(f.data["answer"] for f in facts if f.name == "owner_answered")

    async def decide(self, question: str, reason: str) -> bool | None:
        # A yes was given to what was asked then. A live model may want something else.
        if self._answers and not self._has_gone_live():
            answer: bool | None = self._answers.popleft()
            return answer
        return await self._live.decide(question, reason) if self._live else None


@dataclasses.dataclass(frozen=True)
class ReplayRunner:
    """``AgentRunner`` that points the CLI at the replay server and at an empty config folder."""

    server: ReplayServer
    config_dir: Path
    inner: AgentRunner

    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        env = {
            **options.env,
            "ANTHROPIC_BASE_URL": self.server.url,
            "CLAUDE_CONFIG_DIR": str(self.config_dir),
            # The shell may point the CLI at a cloud provider, which would ignore the line above.
            **{f"CLAUDE_CODE_USE_{name}": "0" for name in OTHER_PROVIDERS},
            "NO_PROXY": "127.0.0.1",
            "no_proxy": "127.0.0.1",
        }
        async for message in self.inner.run(prompt, dataclasses.replace(options, env=env)):
            yield message


@dataclasses.dataclass(frozen=True)
class Again:
    """What came of a replay or a fork."""

    code: int
    log: FolderRunLog
    server: ReplayServer
    events: list[AnyEvent]
    difference: str | None

    @property
    def is_same(self) -> bool:
        played_all = self.server.served == self.server.answers
        return played_all and self.server.stop is None and self.difference is None

    def summary(self) -> str:
        total = self.server.answers
        lines = [f"\n{self.server.served} of {total} recorded answers were played."]
        if self.server.went_live:
            lines.append("Then the live model went on.")
        if self.server.stop:
            lines.append(f"Stopped: {self.server.stop}.")
        lines.append(
            f"First difference: {self.difference}" if self.difference else "No difference."
        )
        return "\n".join([*lines, f"This run was recorded as {self.log.folder.name}."])


def _rebuild(log: RunLog, started: RunStarted, scratch: Path) -> Path:
    project = scratch / "rebuilt" / str(started.job["project"])
    write_files(files_at([started], log, started.seq), project)
    if Workspace(project, scratch / "probe").state() != started.version:
        raise NotReplayable("a secret was taken out of the recorded files, so they differ now")
    return project


async def play(
    log: FolderRunLog,
    settings: Settings,
    scratch: Path,
    out: TextIO,
    *,
    enforce: bool = False,
    live_from: tuple[int, int] | None = None,
    live_checks: ProjectChecks | None = None,
    live_person: Person | None = None,
    accepted: frozenset[str] = frozenset(),
    inner: AgentRunner | None = None,
) -> Again:
    """Run the program again with recorded answers. ``enforce`` turns observing guards back on."""
    redactor = known_secrets(settings)
    read_in(log, redactor)
    old = log.events()
    started = next(e for e in old if isinstance(e, RunStarted))
    if live_from is not None and settings.anthropic_api_key is None:
        raise NotReplayable("a fork asks the live model, so it needs ANTHROPIC_API_KEY")
    key = settings.anthropic_api_key if live_from is not None else NO_KEY
    assert key is not None
    recorded = started.job["args"]
    args = argparse.Namespace(
        path=_rebuild(log, started, scratch),
        goals=recorded["goals"],
        may_edit_code=recorded["may_edit_code"],
        without=[Guard(name) for name in recorded["without"]],
        observe=recorded["observe"] and not enforce,
    )
    facts = [event for event in old if isinstance(event, Fact)]
    run_id = new_run_id()
    new_log = FolderRunLog(settings.runs_dir / run_id)
    recorder = Recorder(
        new_log,
        run_id,
        redactor,
        RULES,
        purpose="replay" if live_from is None else "fork",
        parent_run_id=started.run_id,
    )
    work = scratch / "work"  # where run_fix puts the agent's copy
    server = ReplayServer(
        log,
        str((work / started.job["project"]).resolve()),
        live_from,
        settings.api_base_url,
        redactor,
        accepted,
    )

    def has_gone_live() -> bool:
        return server.went_live

    async with server.running():
        code = await run_fix(
            args,
            settings.model_copy(update=started.job["settings"]),
            StaticKeyProvider(key),
            RecordedChecks(facts, live_checks, has_gone_live),
            RecordedPerson(facts, live_person, has_gone_live),
            ReplayRunner(server, scratch / "claude-config", inner or SdkRunner()),
            scratch,
            out,
            recorder,
        )
    new = new_log.events()
    return Again(code, new_log, server, new, first_difference(old, new))

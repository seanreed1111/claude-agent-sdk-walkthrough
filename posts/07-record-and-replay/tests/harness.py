"""Runs ``dep-doctor fix`` for real, except for the model and the installed packages."""

from __future__ import annotations

import dataclasses
import io
import shutil
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, Message, ResultMessage

from dep_doctor.checks import ProjectChecks
from dep_doctor.cli import _parser
from dep_doctor.failures import RULES
from dep_doctor.fix import run_fix
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.person import Nobody, Person
from dep_doctor.runner import SdkRunner
from runlog.recorder import Recorder, new_run_id
from runlog.redact import Redactor
from runlog.store import FolderRunLog
from tests.fakes import FAKE_KEY, FakeChecks, ScriptedModels, make_settings
from tests.scripted_api import ScriptedApi

EXAMPLE = Path(__file__).parents[1] / "examples" / "order-emails"
BOTH = ("requests=2.34.2", "jinja2=3.1.6")


class LocalRunner:
    """The real CLI, pointed at the scripted API and an empty config folder."""

    retries = "0"

    def __init__(self, url: str, config_dir: Path) -> None:
        self._env = {
            "ANTHROPIC_BASE_URL": url,
            "CLAUDE_CONFIG_DIR": str(config_dir),
            "CLAUDE_CODE_MAX_RETRIES": self.retries,
        }
        self.result: ResultMessage | None = None

    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        options = dataclasses.replace(options, env={**options.env, **self._env})
        async for message in SdkRunner().run(prompt, options):
            if isinstance(message, ResultMessage):
                self.result = message
            yield message


@dataclasses.dataclass
class FixRun:
    log: FolderRunLog | None
    code: int
    output: str
    project: Path
    models: ScriptedModels
    result: ResultMessage | None

    def text(self, name: str = "pyproject.toml") -> str:
        return (self.project / name).read_text()

    @property
    def is_untouched(self) -> bool:
        return all(
            self.text(name) == (EXAMPLE / name).read_text()
            for name in ("pyproject.toml", "order_emails.py")
        )


class FixHarness:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.runs = folder / "runs"
        self._runs = 0

    async def run(
        self,
        models: ScriptedModels,
        *,
        goals: Sequence[str] = BOTH,
        without: Sequence[str] = (),
        person: Person | None = None,
        checks: ProjectChecks | None = None,
        extra_args: Sequence[str] = (),
        is_recorded: bool = False,
        recorder: Recorder | None = None,
        **settings: Any,
    ) -> FixRun:
        self._runs += 1
        folder = self.folder / f"run-{self._runs}"
        project = folder / "order-emails"
        shutil.copytree(EXAMPLE, project)
        argv = ["fix", str(project), *extra_args]
        for goal in goals:
            argv += ["--set", goal]
        for guard in without:
            argv += ["--without", guard]
        out = io.StringIO()
        log = None
        if is_recorded:
            run_id = new_run_id()
            log = FolderRunLog(self.runs / run_id)
            recorder = Recorder(log, run_id, Redactor([FAKE_KEY]), RULES)
        with ScriptedApi(models) as api:
            runner = LocalRunner(api.url, folder / "claude-config")
            code = await run_fix(
                _parser().parse_args(argv),
                make_settings(**settings),
                StaticKeyProvider(FAKE_KEY),
                checks or FakeChecks(),
                person or Nobody(),
                runner,
                folder / "scratch",
                out,
                recorder,
            )
        return FixRun(log, code, out.getvalue(), project, models, runner.result)

"""Runs ``dep-doctor fix`` for real, except for the model and the package index."""

from __future__ import annotations

import dataclasses
import io
import shutil
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from dep_doctor.chat import ChatClient
from dep_doctor.checks import ProjectChecks
from dep_doctor.cli import _parser, run_fix
from dep_doctor.keys import StaticKeyProvider
from tests.fakes import FAKE_KEY, FakeChecks, FakeIndex, make_settings
from tests.scripted_api import Block, ScriptedApi, call

EXAMPLES = Path(__file__).parents[2] / "examples"
LATEST = {"requests": "2.34.2", "urllib3": "2.8.1", "jinja2": "3.1.6"}


@dataclasses.dataclass
class FixRun:
    """What one run left behind."""

    code: int
    output: str
    pyproject: str
    api: ScriptedApi
    options: ClaudeAgentOptions


class FixHarness:
    """The order-emails example in a temp folder, the real CLI, and a scripted model."""

    def __init__(self, tmp_path: Path) -> None:
        self.project = tmp_path / "order-emails"
        shutil.copytree(EXAMPLES / "order-emails", self.project)
        self.pyproject = self.project / "pyproject.toml"
        self.original = self.pyproject.read_text()
        self._config_dir = tmp_path / "claude-config"

    def bump(self, name: str, old: str, new: str) -> Block:
        """An Edit call that moves one pin."""
        return call(
            "Edit",
            file_path=str(self.pyproject),
            old_string=f'"{name}=={old}"',
            new_string=f'"{name}=={new}"',
        )

    def read(self) -> Block:
        return call("Read", file_path=str(self.pyproject))

    async def run(
        self,
        turns: list[list[Block]],
        checks: ProjectChecks | None = None,
        tweak: Callable[[ClaudeAgentOptions], ClaudeAgentOptions] = lambda options: options,
        **settings: Any,
    ) -> FixRun:
        seen: list[ClaudeAgentOptions] = []
        report = EXAMPLES / "order-emails-report.json"
        argv = ["fix", str(self.project), "--report", str(report), "--trust-project-code"]
        args = _parser().parse_args(argv)
        out = io.StringIO()
        with ScriptedApi(turns) as api:

            def connect(options: ClaudeAgentOptions) -> AbstractAsyncContextManager[ChatClient]:
                env = {
                    **options.env,
                    "ANTHROPIC_BASE_URL": api.url,
                    "CLAUDE_CONFIG_DIR": str(self._config_dir),
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                }
                seen.append(tweak(dataclasses.replace(options, env=env)))
                return ClaudeSDKClient(seen[-1])

            code = await run_fix(
                args,
                make_settings(**settings),
                StaticKeyProvider(FAKE_KEY),
                FakeIndex(LATEST),
                checks or FakeChecks(),
                connect,
                out,
            )
        return FixRun(code, out.getvalue(), self.pyproject.read_text(), api, seen[0])


@pytest.fixture
def harness(tmp_path: Path) -> FixHarness:
    return FixHarness(tmp_path)

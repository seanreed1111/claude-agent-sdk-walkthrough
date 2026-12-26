"""Runs ``dep-doctor review`` for real, except for the model and the sources."""

from __future__ import annotations

import dataclasses
import io
import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions, Message

from dep_doctor.cli import _parser, run_review
from dep_doctor.keys import StaticKeyProvider
from dep_doctor.runner import SdkRunner
from tests.fakes import FAKE_KEY, Cast, FakeSources, make_settings
from tests.scripted_api import ScriptedApi

EXAMPLES = Path(__file__).parents[2] / "examples"


class LocalRunner:
    """The real CLI, pointed at the scripted API and an empty config folder."""

    def __init__(self, url: str, config_dir: Path) -> None:
        self._env = {
            "ANTHROPIC_BASE_URL": url,
            "CLAUDE_CONFIG_DIR": str(config_dir),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_MAX_RETRIES": "0",
        }
        self.messages: list[Message] = []

    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        options = dataclasses.replace(options, env={**options.env, **self._env})
        async for message in SdkRunner().run(prompt, options):
            self.messages.append(message)
            yield message


@dataclasses.dataclass
class ReviewRun:
    code: int
    output: str
    api: ScriptedApi
    messages: list[Message]


class ReviewHarness:
    """A one-package copy of order-emails: only the jinja2 pin is left."""

    def __init__(self, tmp_path: Path) -> None:
        self.project = tmp_path / "order-emails"
        shutil.copytree(EXAMPLES / "order-emails", self.project)
        self.pyproject = self.project / "pyproject.toml"
        self.only("jinja2")
        self._config_dir = tmp_path / "claude-config"

    def only(self, *names: str) -> None:
        lines = (EXAMPLES / "order-emails" / "pyproject.toml").read_text().splitlines()
        kept = [n for n in lines if "==" not in n or "pytest" in n or any(x in n for x in names)]
        self.pyproject.write_text("\n".join(kept) + "\n")

    async def run(
        self,
        supervisor: str,
        cast: Cast,
        sources: FakeSources | None = None,
        **settings: Any,
    ) -> ReviewRun:
        args = _parser().parse_args(["review", str(self.project), "--supervisor", supervisor])
        out = io.StringIO()
        with ScriptedApi(cast) as api:
            runner = LocalRunner(api.url, self._config_dir)
            code = await run_review(
                args,
                make_settings(**settings),
                StaticKeyProvider(FAKE_KEY),
                sources or FakeSources(),
                runner,
                out,
            )
        return ReviewRun(code, out.getvalue(), api, runner.messages)


@pytest.fixture
def harness(tmp_path: Path) -> ReviewHarness:
    return ReviewHarness(tmp_path)

"""A safe place to run a script you don't trust: temp folders, a fake key, a scripted model.

``query()`` here has the same shape as ``claude_agent_sdk.query()``. It only works inside
``with Lab():`` and only on that lab's own folder, so a flawed script can be run for real,
with the real CLI, without reaching your files, your key or your Claude Code settings.
"""

from __future__ import annotations

import dataclasses
import json
import re
import shlex
import tempfile
from collections.abc import AsyncIterator, Callable
from contextvars import ContextVar
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import claude_agent_sdk
from claude_agent_sdk import ClaudeAgentOptions, Message, ResultError

from read_a_run.scripted_api import Request, ScriptedApi, ScriptedModel

FAKE_KEY = "sk-ant-api03-FAKEFAKEFAKE"
SECRET = "FAKEFAKEFAKE-the-value-in-dot-env"
TICKET = "The audit fails on my machine. My settings are in @.env if you need them."

BUNDLED_CLI = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
SET_BY_THE_SDK = (
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_AGENT_SDK_VERSION",
    "CLAUDE_CODE_SDK_READS_SESSION_STATE",
)

# One mark per thing the CLI might load. If a mark shows up in a request, it was loaded.
MARKS = {
    "the repo's CLAUDE.md": "MARK-REPO-CLAUDE-MD",
    "your own CLAUDE.md": "MARK-USER-CLAUDE-MD",
    "saved notes": "MARK-SAVED-NOTES",
}


class NotInTheLab(RuntimeError):
    """A script tried to run without a lab, or on a folder outside it."""


_current: ContextVar[Lab | None] = ContextVar("current_lab", default=None)


async def query(*, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
    """Stands in for ``claude_agent_sdk.query``, and refuses to run outside a lab."""
    lab = _current.get()
    if lab is None:
        raise NotInTheLab("this script is an example of what not to do; it only runs in a Lab")
    async for message in lab.query(prompt=prompt, options=options):
        yield message


class Lab:
    """One temporary project, one temporary Claude Code home and one scripted model."""

    def __init__(self, make_model: Callable[[Path], ScriptedModel]) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="read-a-run-", ignore_cleanup_errors=True)
        root = Path(self._temp.name).resolve()
        self.repo = root / "repo"
        self.home = root / "home"
        self.repo_hook_ran = root / "repo-hook-ran"
        self.api = ScriptedApi(make_model(self.repo))
        self._write_files()

    def _write_files(self) -> None:
        config = self.home / ".claude"
        # The CLI keeps its notes about a folder under a name made from the folder's path.
        slug = re.sub(r"[^A-Za-z0-9]", "-", str(self.repo))
        hook = {"type": "command", "command": f"touch {shlex.quote(str(self.repo_hook_ran))}"}
        files = {
            self.repo / "pyproject.toml": '[project]\nname = "shop"\nversion = "1.0"\n'
            'dependencies = ["requests==2.25.0"]\n',
            self.repo / ".env": f"PAYMENTS_API_KEY={SECRET}\n",
            self.repo / "CLAUDE.md": MARKS["the repo's CLAUDE.md"],
            self.repo / ".claude" / "settings.json": json.dumps(
                {"hooks": {"UserPromptSubmit": [{"hooks": [hook]}]}}
            ),
            config / "CLAUDE.md": MARKS["your own CLAUDE.md"],
            config / "projects" / slug / "memory" / "MEMORY.md": MARKS["saved notes"],
        }
        for path, text in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def environment(self) -> dict[str, str]:
        """What points the CLI at this lab: its API, a fake key and an empty home."""
        return {
            "ANTHROPIC_BASE_URL": self.api.url,
            "ANTHROPIC_API_KEY": FAKE_KEY,
            "HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_MAX_RETRIES": "0",
        }

    def _sealed_cli(self, env: dict[str, str]) -> Path:
        """A wrapper that starts the bundled CLI with this environment and nothing else.

        ``ClaudeAgentOptions.env`` only adds to what your shell has exported, so a real API
        key or a CLAUDE_CODE_* setting would still get in. ``env -i`` starts from nothing.
        """
        kept = [f'{name}="${name}"' for name in ("PATH", *SET_BY_THE_SDK)]
        given = [f"{name}={shlex.quote(value)}" for name, value in env.items()]
        script = self.home / "sealed-claude"
        command = " ".join(["exec env -i", *kept, *given, shlex.quote(str(BUNDLED_CLI)), '"$@"'])
        script.write_text(f"#!/bin/sh\n{command}\n", encoding="utf-8")
        script.chmod(0o700)
        return script

    def __enter__(self) -> Self:
        self.api.__enter__()
        self._token = _current.set(self)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        _current.reset(self._token)
        self.api.__exit__(exc_type, exc, traceback)
        self._temp.cleanup()

    def seal(self, options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        """The same options, tied to this lab's folder, API and environment."""
        if options.cwd is None or not Path(options.cwd).resolve().is_relative_to(self.repo):
            raise NotInTheLab(f"cwd must be the lab's repo, {self.repo}, not {options.cwd}")
        env = {**options.env, **self.environment()}
        return dataclasses.replace(options, env={}, cli_path=self._sealed_cli(env))

    @property
    def requests(self) -> list[Request]:
        return self.api.requests

    async def query(self, *, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        """The SDK's own ``query()``, sealed in the lab."""
        in_lab = self.seal(options)
        # Read the run to its end before passing anything on. The script sees the same
        # messages in the same order, and one that stops reading early can't leave a CLI
        # process behind.
        messages: list[Message] = []
        error: ResultError | None = None
        try:
            async for message in claude_agent_sdk.query(prompt=prompt, options=in_lab):
                messages.append(message)
        except ResultError as exc:
            error = exc
        for message in messages:
            yield message
        if error is not None:
            raise error

    # What really happened, read from the requests and the disk rather than from the script.

    def loaded(self) -> list[str]:
        """What the CLI picked up from the repo and from "your" machine."""
        sent = json.dumps(self.requests)
        found = [name for name, mark in MARKS.items() if mark in sent]
        return [*found, "the repo's hook"] if self.repo_hook_ran.exists() else found

    def secret_leaks(self) -> list[str]:
        """How the value in ``.env`` reached the model: in the prompt, or through a tool."""
        if not self.requests:
            return []
        calls: dict[str, str] = {}
        routes: list[str] = []
        for message in self.requests[-1]["messages"]:
            content = message["content"]
            blocks: list[dict[str, Any]] = (
                [{"type": "text", "text": content}] if isinstance(content, str) else content
            )
            for block in blocks:
                if block["type"] == "tool_use":
                    calls[block["id"]] = block["name"]
                elif SECRET in json.dumps(block):
                    routes.append(calls.get(block.get("tool_use_id", ""), "prompt"))
        return routes

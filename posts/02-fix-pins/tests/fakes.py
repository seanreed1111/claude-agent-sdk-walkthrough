"""Fakes and message builders for offline tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterable
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    Message,
    ResultError,
    ResultMessage,
    SystemMessage,
    TextBlock,
)
from pydantic import SecretStr

from dep_doctor.checks import CheckResult
from dep_doctor.config import Settings
from dep_doctor.pypi import PackageNotFound
from osv_mcp.osv import Advisory

FAKE_KEY = SecretStr("sk-ant-api03-FAKEFAKEFAKE")


def make_settings(**overrides: Any) -> Settings:
    """Settings built from keyword arguments only: no env vars, no .env file."""
    return Settings(_env_file=None, **overrides)


def init_message() -> SystemMessage:
    return SystemMessage(
        subtype="init", data={"model": "claude-sonnet-5-5", "tools": [], "session_id": "s-1"}
    )


def text_message(text: str) -> AssistantMessage:
    return AssistantMessage(content=[TextBlock(text=text)], model="claude-sonnet-5-5")


def result_message(
    subtype: str = "success", *, is_error: bool = False, **extra: Any
) -> ResultMessage:
    return ResultMessage(
        subtype=subtype,
        duration_ms=1200,
        duration_api_ms=1000,
        is_error=is_error,
        num_turns=1,
        session_id="s-1",
        total_cost_usd=0.0123,
        **extra,
    )


class FakeRunner:
    """An AgentRunner that yields scripted messages, then optionally raises."""

    def __init__(self, messages: Iterable[Message], raise_after: Exception | None = None) -> None:
        self.messages = list(messages)
        self.raise_after = raise_after
        self.calls: list[tuple[str, ClaudeAgentOptions]] = []

    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        self.calls.append((prompt, options))
        for message in self.messages:
            yield message
        if self.raise_after is not None:
            raise self.raise_after


class FakeChatClient:
    """Stands in for ClaudeSDKClient: one scripted reply per query()."""

    def __init__(self, replies: Iterable[list[Message]]) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def query(self, prompt: str) -> None:
        self.prompts.append(prompt)

    async def receive_response(self) -> AsyncIterator[Message]:
        for message in self.replies.pop(0):
            yield message


def result_error(subtype: str) -> ResultError:
    return ResultError("run failed", data={"subtype": subtype, "errors": ["budget reached"]})


class FakeIndex:
    """A PackageIndex with canned answers."""

    def __init__(self, versions: dict[str, str] | None = None) -> None:
        self.versions = versions or {"requests": "2.33.1", "jinja2": "3.1.6"}

    async def latest_version(self, name: str) -> str:
        if name not in self.versions:
            raise PackageNotFound(name)
        return self.versions[name]


class FakeVulnDB:
    """A VulnerabilityDB with canned advisories."""

    async def query(self, package: str, version: str) -> list[Advisory]:
        if (package, version) == ("requests", "2.25.0"):
            return [Advisory(id="GHSA-j8r2-6x86-q33q", aliases=["CVE-2023-32681"])]
        return []


class FakeChecks:
    """ProjectChecks that judge ``pyproject.toml`` with plain functions, running nothing."""

    def __init__(
        self,
        resolves: Callable[[str], bool] = lambda text: True,
        passes: Callable[[str], bool] = lambda text: True,
    ) -> None:
        self._resolves = resolves
        self._passes = passes
        self.resolved: list[str] = []
        self.tested: list[str] = []

    async def resolve(self, project_dir: Path) -> CheckResult:
        text = (project_dir / "pyproject.toml").read_text()
        self.resolved.append(text)
        ok = self._resolves(text)
        return CheckResult(ok, "" if ok else "RESOLVER OUTPUT: no version of urllib3==2.7.9")

    async def run_tests(self, project_dir: Path) -> CheckResult:
        text = (project_dir / "pyproject.toml").read_text()
        self.tested.append(text)
        ok = self._passes(text)
        return CheckResult(ok, "3 passed" if ok else "TEST OUTPUT: cannot import contextfilter")


SAMPLE_REPORT: dict[str, Any] = {
    "project": "sample-project",
    "summary": "Two pins have known advisories. Upgrade requests first.",
    "findings": [
        {
            "name": "requests",
            "pinned": "2.25.0",
            "latest": "2.33.1",
            "advisories": ["GHSA-j8r2-6x86-q33q"],
            "severity": "medium",
            "recommendation": "Upgrade to 2.33.1.",
        },
        {
            "name": "pyyaml",
            "pinned": "5.3.1",
            "latest": None,
            "advisories": [],
            "severity": "none",
            "recommendation": "Check the latest release.",
        },
    ],
}

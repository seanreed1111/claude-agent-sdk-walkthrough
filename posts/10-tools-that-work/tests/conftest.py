"""Shared test setup. No test here reads or writes environment variables.

``--tools FILE`` chooses whose tools the checks in ``tests/steps`` play. ``lesson check`` passes
your ``workbench/tools.py``. On its own, ``pytest`` plays the finished answer.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache, partial
from pathlib import Path
from typing import Any

import anyio
import pytest

from tools_that_work.agent import MakeServer
from tools_that_work.jobs import Job
from tools_that_work.lab import Played, ask, play
from tools_that_work.load import LAST_STEP, answer, load_tools
from tools_that_work.rooms import InMemoryRooms
from tools_that_work.what_was_sent import ToolCall

PlayJob = Callable[..., Played]
AskTools = Callable[..., list[ToolCall]]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--tools", type=Path, default=answer(LAST_STEP), help="the tools to check")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def make_server(request: pytest.FixtureRequest) -> MakeServer:
    return load_tools(request.config.getoption("--tools"))


@pytest.fixture(scope="session")
def play_job(make_server: MakeServer) -> PlayJob:
    """Plays a job with the chosen tools. Each job is played once and shared by the checks."""
    jobs: dict[str, Job] = {}

    @cache
    def played(name: str, variant: frozenset[str]) -> Played:
        variants: dict[str, Any] = dict.fromkeys(variant, True)

        async def run() -> Played:
            return await play(make_server, jobs[name], **variants)

        return anyio.run(run)

    def play_it(job: Job, *variant: str) -> Played:
        jobs[job.name] = job
        return played(job.name, frozenset(variant))

    return play_it


@pytest.fixture(scope="session")
def ask_tools(make_server: MakeServer) -> AskTools:
    """Calls the chosen tools directly, one after the other, without the played model."""

    def ask_them(
        *calls: tuple[str, dict[str, Any]], system: InMemoryRooms | None = None
    ) -> list[ToolCall]:
        return anyio.run(partial(ask, make_server, *calls, system=system))

    return ask_them

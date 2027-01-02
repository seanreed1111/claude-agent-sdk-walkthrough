"""Shared test setup. No test here reads or writes environment variables.

``--agent FOLDER`` chooses whose code the checks in ``tests/steps`` play. ``lesson check`` passes
your ``workbench`` folder. On its own, ``pytest`` plays the finished answer.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path

import anyio
import pytest

from skills_that_load.jobs import Job
from skills_that_load.lab import Played, play
from skills_that_load.load import LAST_STEP, answer, load_agent

PlayJob = Callable[..., Played]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--agent", type=Path, default=answer(LAST_STEP), help="the code to check")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def agent_folder(request: pytest.FixtureRequest) -> Path:
    folder: Path = request.config.getoption("--agent")
    return folder


@pytest.fixture(scope="session")
def play_job(agent_folder: Path) -> PlayJob:
    """Plays a job with the chosen agent. Each job is played once and shared by the checks."""
    make_agent = load_agent(agent_folder)
    jobs: dict[str, Job] = {}

    @cache
    def played(name: str, variant: frozenset[str]) -> Played:
        async def run() -> Played:
            return await play(make_agent, jobs[name], **dict.fromkeys(variant, True))

        return anyio.run(run)

    def play_it(job: Job, *variant: str) -> Played:
        jobs[job.name] = job
        return played(job.name, frozenset(variant))

    return play_it

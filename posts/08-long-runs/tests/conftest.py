"""Shared test setup. No test here reads or writes environment variables.

``--cleaner FILE`` chooses whose code the checks in ``tests/steps`` play. ``lesson check`` passes
your ``workbench/cleaner.py``. On its own, ``pytest`` plays the finished answer.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path

import anyio
import pytest

from long_runs.jobs import Job
from long_runs.lab import Played, play
from long_runs.load import LAST_STEP, answer, load_cleaner

PlayJob = Callable[..., Played]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--cleaner", type=Path, default=answer(LAST_STEP), help="the code to check")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def play_job(request: pytest.FixtureRequest) -> PlayJob:
    """Plays a job with the chosen cleaner. Each job is played once and shared by the checks."""
    make_cleaner = load_cleaner(request.config.getoption("--cleaner"))
    jobs: dict[str, Job] = {}

    @cache
    def played(name: str, variant: frozenset[str]) -> Played:
        async def run() -> Played:
            return await play(make_cleaner, jobs[name], **dict.fromkeys(variant, True))

        return anyio.run(run)

    def play_it(job: Job, *variant: str) -> Played:
        jobs[job.name] = job
        return played(job.name, frozenset(variant))

    return play_it

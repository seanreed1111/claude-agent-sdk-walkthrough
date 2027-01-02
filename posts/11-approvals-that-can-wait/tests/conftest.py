"""Shared test setup. No test here reads or writes environment variables.

``--approvals FILE`` chooses whose code the checks in ``tests/steps`` play. ``lesson check`` passes
your ``workbench/approvals.py``. On its own, ``pytest`` plays the finished answer.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache, partial
from pathlib import Path

import anyio
import pytest

from approvals_that_wait.jobs import Job
from approvals_that_wait.lab import Load, Played, play
from approvals_that_wait.load import LAST_STEP, answer, load_approvals

PlayJob = Callable[..., Played]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--approvals", type=Path, default=answer(LAST_STEP), help="whose code to play")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def load(request: pytest.FixtureRequest) -> Load:
    return partial(load_approvals, request.config.getoption("--approvals"))


@pytest.fixture(scope="session")
def play_job(load: Load) -> PlayJob:
    """Plays a job with the chosen code. Each job is played once and shared by the checks."""
    jobs: dict[str, Job] = {}

    @cache
    def played(name: str, variant: frozenset[str]) -> Played:
        return anyio.run(partial(play, load, jobs[name], **dict.fromkeys(variant, True)))

    def play_it(job: Job, *variant: str) -> Played:
        jobs[job.name] = job
        return played(job.name, frozenset(variant))

    return play_it

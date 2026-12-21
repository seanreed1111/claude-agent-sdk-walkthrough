"""Shared test setup. No test here reads or writes environment variables."""

from __future__ import annotations

import pytest


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"

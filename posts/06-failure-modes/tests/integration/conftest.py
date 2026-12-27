from __future__ import annotations

from pathlib import Path

import pytest

from tests.harness import FixHarness


@pytest.fixture
def harness(tmp_path: Path) -> FixHarness:
    return FixHarness(tmp_path)

"""Makes the kept recording again, for example after raising the SDK's version.

uv run python -m tests.rerecord
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import anyio

from runlog.store import keep
from tests.harness import FixHarness
from tests.recordings import record

KEPT = Path(__file__).parent / "kept" / "stale-tests"


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        _, log = await record(FixHarness(Path(folder)), "stale-tests")
        shutil.rmtree(KEPT, ignore_errors=True)
        keep(log, KEPT)


if __name__ == "__main__":
    anyio.run(main)

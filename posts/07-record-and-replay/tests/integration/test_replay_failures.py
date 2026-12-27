"""Every failure of post 6 becomes a test: it replays exactly, and its guard now stops it."""

from __future__ import annotations

import pytest

from tests.harness import FixHarness
from tests.recordings import EXPECTED, codes, record, replay

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("name", EXPECTED)
async def test_a_failure_replays_exactly_and_stops_at_its_guard(
    harness: FixHarness, name: str
) -> None:
    run, log = await record(harness, name)

    same = await replay(harness, log, "same")
    assert same.is_same, same.summary()
    assert same.server.served == len(log.calls()) and same.code == run.code
    assert codes(same.events) == codes(log.events())

    guarded = await replay(harness, log, "guarded", enforce=True)
    assert guarded.server.stop is not None and guarded.difference is not None
    assert (
        "is refused" in guarded.difference
        or "tool.refused" in guarded.difference
        or (name == "early-stop" and "sent back" in guarded.difference)
    )

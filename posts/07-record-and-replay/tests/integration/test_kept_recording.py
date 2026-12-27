"""A failed run from the past, kept as a test. No model is called, and nothing real is touched.

The recording holds a run in which the agent tested too early and reported success. The test
says that today's guards stop it at exactly that point.
"""

from __future__ import annotations

import pytest

from runlog.events import ToolRefused
from runlog.store import FolderRunLog
from tests.harness import FixHarness
from tests.recordings import codes, replay
from tests.rerecord import KEPT

pytestmark = pytest.mark.anyio


async def test_the_guards_stop_an_untested_change(harness: FixHarness) -> None:
    log = FolderRunLog(KEPT)
    assert codes(log.events()) == {"STALE_CHECK"}  # what went wrong back then

    again = await replay(harness, log, "again", enforce=True)

    (refused,) = [event for event in again.events if isinstance(event, ToolRefused)]
    assert refused.tool == "StructuredOutput"
    assert "the tests haven't run on this version of the files" in refused.reason
    assert again.server.served == again.server.answers  # up to there, all was the same
    assert again.code == 1


async def test_without_the_guards_it_would_happen_again(harness: FixHarness) -> None:
    again = await replay(harness, FolderRunLog(KEPT), "again")
    assert again.is_same, again.summary()

"""The shared drive and its tools, without an agent."""

from __future__ import annotations

from datetime import date

import pytest

from long_runs.drive import Decision, Folder, InMemoryDrive, NoSuchFolder
from long_runs.jobs import LONG, MAIN, MOSTLY_KEPT, SHORT, Job

pytestmark = pytest.mark.anyio


def drive() -> InMemoryDrive:
    return InMemoryDrive([Folder("a", "Sales", date(2022, 1, 2), "Question: why?", 100)])


async def test_it_writes_down_every_decision() -> None:
    shared = drive()
    await shared.keep("a", "still used")
    await shared.delete("a")
    assert list(shared.decisions) == [Decision("a", "kept", "still used"), Decision("a", "deleted")]
    assert shared.names() == []


async def test_a_deleted_folder_is_gone_for_every_call() -> None:
    shared = drive()
    await shared.delete("a")
    for action in (shared.inspect("a"), shared.delete("a"), shared.keep("a", "")):
        with pytest.raises(NoSuchFolder):
            await action
    assert len(shared.decisions) == 1


async def test_a_listing_has_the_facts_first_and_the_length_it_was_given() -> None:
    text = await drive().inspect("a")
    assert text.startswith("Folder: a\nProject: Sales\nLast opened: 2022-01-02\nNote: Question")
    assert len(text.partition("Files: ")[2]) == 100


@pytest.mark.parametrize("job", [MAIN, SHORT, LONG, MOSTLY_KEPT], ids=lambda job: job.name)
def test_every_listing_is_short_enough_to_reach_the_model_whole(job: Job) -> None:
    assert all(len(folder.describe()) < 50_000 for folder in job.folders)
    assert len({folder.name for folder in job.folders}) == len(job.folders)

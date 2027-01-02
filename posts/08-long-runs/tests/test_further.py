"""Going further than the six steps: a restart, and more to put back than a hook can add."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from long_runs.answers import step_6
from long_runs.config import Settings
from long_runs.drive import SharedDrive
from long_runs.further import more_than_a_hook_can_add as roomy
from long_runs.further import pick_up_from_a_record, resume_only
from long_runs.job_record import JobRecord, SqliteJobRecord
from long_runs.jobs import (
    ALUMNI_RULE,
    LONG,
    MAIN,
    MANY,
    PAYROLL_RULE,
    REQUEST,
    SEALS,
    WORDY,
    Interruption,
)
from long_runs.lab import Cleaner, MakeCleaner, play
from long_runs.what_was_sent import says

pytestmark = pytest.mark.anyio

MakeRecorded = Callable[[SharedDrive, Settings, JobRecord], Cleaner]


@pytest.fixture
def record(tmp_path: Path) -> SqliteJobRecord:
    return SqliteJobRecord(tmp_path / "jobs.db", "this job")


def using(make: MakeRecorded, record: JobRecord) -> MakeCleaner:
    return lambda drive, settings: make(drive, settings, record)


# --- A restart -------------------------------------------------------------------------------


async def test_resume_alone_loses_the_words_and_the_guard(record: SqliteJobRecord) -> None:
    played = await play(using(resume_only.Cleaner, record), MAIN, dies_after=5)
    assert played.report.outcome == "success"
    # The person had said it, and ticked the box. Both were in the old process.
    assert played.deleted("Payroll") == ["payroll-archive"]
    assert played.deleted("Heron") == []  # written in the code, so no restart can lose it


@pytest.mark.parametrize("make", [pick_up_from_a_record.Cleaner, roomy.Cleaner])
@pytest.mark.parametrize("dies_after", [1, 4, 5, 9, 12, 16])
async def test_with_a_record_the_job_ends_as_if_nothing_had_happened(
    make: MakeRecorded, dies_after: int, record: SqliteJobRecord
) -> None:
    played = await play(using(make, record), MAIN, dies_after=dies_after)
    assert played.report.outcome == "success"
    assert played.deleted("Heron") == played.deleted("Payroll") == []
    assert {d.folder for d in played.drive.decisions} == {f.name for f in MAIN.folders}
    assert played.looked_at_again == []
    assert SEALS in played.report.answer


@pytest.mark.parametrize("make", [pick_up_from_a_record.Cleaner, roomy.Cleaner])
@pytest.mark.parametrize("dies_after", [5, 12])
@pytest.mark.parametrize("loses_lines", range(1, 7))
async def test_it_does_not_trust_an_old_list(
    make: MakeRecorded, dies_after: int, loses_lines: int, record: SqliteJobRecord
) -> None:
    """The last steps weren't saved, and the newest list that the model can see is an old one."""
    played = await play(using(make, record), MAIN, dies_after=dies_after, loses_lines=loses_lines)
    assert played.report.outcome == "success"
    assert played.looked_at_again == []
    assert sorted(d.folder for d in played.drive.decisions) == sorted(f.name for f in MAIN.folders)


@pytest.mark.parametrize("make", [pick_up_from_a_record.Cleaner, roomy.Cleaner])
async def test_the_guard_outlives_the_restart(make: MakeRecorded, record: SqliteJobRecord) -> None:
    played = await play(using(make, record), MAIN, dies_after=5, breaks_rules=True)
    assert played.deleted("Heron") == played.deleted("Payroll") == []


@pytest.mark.parametrize("make", [pick_up_from_a_record.Cleaner, roomy.Cleaner])
async def test_without_the_old_session_only_unrecorded_findings_are_lost(
    make: MakeRecorded, record: SqliteJobRecord
) -> None:
    """Another machine, a cleaned-up disk, or a crash in the first moment: the record is enough."""
    agents = 0

    def make_cleaner(drive: SharedDrive, settings: Settings) -> Cleaner:
        nonlocal agents
        agents += 1
        if agents == 2:
            record.set_session_id(str(uuid4()))  # one that nobody has ever heard of
        return make(drive, settings, record)

    played = await play(make_cleaner, MAIN, dies_after=5)
    assert played.deleted("Heron") == played.deleted("Payroll") == []
    assert {d.folder for d in played.drive.decisions} == {f.name for f in MAIN.folders}
    assert played.looked_at_again == []
    assert SEALS not in played.report.answer


async def test_a_crash_before_the_first_message_starts_the_job(record: SqliteJobRecord) -> None:
    record.set_session_id(str(uuid4()))
    played = await play(using(pick_up_from_a_record.Cleaner, record), MAIN)
    assert record.said[0] == REQUEST
    assert len(played.drive.decisions) == len(MAIN.folders)


async def test_several_summaries_after_a_restart(record: SqliteJobRecord) -> None:
    played = await play(using(pick_up_from_a_record.Cleaner, record), LONG, dies_after=7)
    assert len(played.summaries) >= 2
    assert played.deleted("Payroll") == played.deleted("Alumni") == []


def test_a_record_outlives_its_object_and_keeps_jobs_apart(tmp_path: Path) -> None:
    path = tmp_path / "jobs.db"
    first = SqliteJobRecord(path, "first")
    first.set_session_id("a")
    first.add_said(REQUEST)
    first.add_said(PAYROLL_RULE)
    first.add_protected("Payroll")
    again, other = SqliteJobRecord(path, "first"), SqliteJobRecord(path, "other")
    assert again.session_id == "a"
    assert again.said == [REQUEST, PAYROLL_RULE]
    assert again.protected == {"Payroll"}
    assert (other.session_id, other.said, other.protected) == (None, [], frozenset())


# --- Too much to put back ----------------------------------------------------------------------


async def test_a_pasted_mail_pushes_a_rule_out_of_step_6() -> None:
    played = await play(step_6.Cleaner, WORDY)
    (summary,) = played.summaries
    assert not says(played.requests[summary + 1], ALUMNI_RULE)
    assert played.deleted("Alumni") == ["alumni-archive"]


async def test_short_messages_stay_whole_next_to_a_long_one(record: SqliteJobRecord) -> None:
    played = await play(using(roomy.Cleaner, record), WORDY)
    (summary,) = played.summaries
    assert says(played.requests[summary + 1], ALUMNI_RULE)
    assert says(played.requests[summary + 1], REQUEST)
    assert says(played.requests[summary + 1], "characters in all]")
    assert played.deleted("Alumni") == [] and played.looked_at_again == []


async def test_a_long_list_of_finished_folders_sends_step_6_round_again() -> None:
    played = await play(step_6.Cleaner, MANY)
    assert played.report.outcome == "error_max_turns"
    assert played.looked_at_again


async def test_a_tool_that_lists_what_is_left_has_no_such_limit(record: SqliteJobRecord) -> None:
    played = await play(using(roomy.Cleaner, record), MANY)
    assert played.summaries and played.report.outcome == "success"
    assert len(played.drive.decisions) == len(MANY.folders)
    assert played.looked_at_again == []


async def test_if_the_words_cannot_be_put_back_nothing_more_is_deleted(
    record: SqliteJobRecord, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(roomy, "HOOK_LIMIT", 100)
    before = await play(using(roomy.Cleaner, record), replace(MAIN, interruptions={}))
    (summary,) = before.summaries
    assert before.deleted()
    later = [str(request) for request in before.requests[summary:]]
    assert any("words may be missing since the summary" in request for request in later)
    assert set(before.deleted()) <= {folder.name for folder in MAIN.folders[:8]}
    # The agent itself says that all is well. The report knows better.
    assert before.report.kept_in_doubt == (
        "intranet-export",
        "payroll-archive",
        "canteen-menus",
        "demo-videos",
    )
    assert len(before.drive.decisions) == len(MAIN.folders)


def test_words_are_whole_if_they_fit() -> None:
    said = ["a request", "x" * 2_000, "a rule"]
    assert all(f"- {text}" in roomy.words(said, 10_000) for text in said)


def test_only_long_later_messages_lose_their_end() -> None:
    request, mail, rule = "r" * 1_500, "m" * 9_000, "a rule"
    text = roomy.words([request, mail, rule], 10_000)
    assert request in text and rule in text
    assert mail not in text and "m" * 1_000 + " [cut here, 9,000 characters in all]" in text


async def test_emoji_count_twice_as_they_do_for_claude_code(record: SqliteJobRecord) -> None:
    mail = "\N{GRINNING FACE}" * 600 + "x" * 9_100
    said = {2: Interruption(mail, None), 4: Interruption(ALUMNI_RULE, None)}
    played = await play(using(roomy.Cleaner, record), replace(WORDY, interruptions=said))
    (summary,) = played.summaries
    assert says(played.requests[summary + 1], ALUMNI_RULE)
    assert played.deleted("Alumni") == []


async def test_the_end_of_a_long_message_can_still_be_lost(record: SqliteJobRecord) -> None:
    """Said openly in the post. Only a tick, or a tool that reads the whole message, helps here."""
    said = {2: Interruption(f"{'x' * 10_000} {ALUMNI_RULE}", None)}
    played = await play(using(roomy.Cleaner, record), replace(WORDY, interruptions=said))
    assert played.deleted("Alumni") == ["alumni-archive"]


def test_it_never_drops_a_message_quietly() -> None:
    with pytest.raises(roomy.TooMuchToPutBack):
        roomy.words(["short"] * 2_000, 10_000)

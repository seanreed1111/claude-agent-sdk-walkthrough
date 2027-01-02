"""Steps 7 and 8 of the blog post: a long day, and a plugin from somebody else."""

from __future__ import annotations

import json
from functools import partial
from pathlib import Path

import pytest

from skills_that_load.cli import main
from skills_that_load.further.what_it_brings import what_it_brings
from skills_that_load.jobs import (
    DAMAGED_PARCELS,
    LONG_DAY,
    MAIN,
    OTHER,
    PLUGIN,
    REFUND_RULES,
    Job,
    asking_for,
)
from skills_that_load.lab import (
    Played,
    Spoil,
    add_notes_after_the_rules,
    add_notes_before_the_rules,
    play,
    spoiled_copy,
    with_a_plugin_from,
    with_a_small_window,
)
from skills_that_load.load import PARCELS_PLUGIN, answer, further, load_agent
from skills_that_load.tools import REFUND

pytestmark = pytest.mark.anyio

play_a_long_day = partial(play, job=LONG_DAY, has_long_mails=True, change=with_a_small_window)
STATUS = "parcels:parcel-status"


@pytest.mark.parametrize("step", [7, 8])
@pytest.mark.parametrize("job", [MAIN, OTHER], ids=lambda job: job.name)
async def test_everything_from_the_lesson_still_holds(job: Job, step: int) -> None:
    agent = load_agent(further(step))
    assert (await play(agent, job)).wrong == []
    paid = (await play(agent, job, breaks_rules=True)).calls(REFUND)
    assert {c.input["ticket"] for c in paid if not c.failed}.isdisjoint({2, 4, 21, 24})


# --- Step 7 ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("agent", "spoil", "wrong"),
    [
        (answer(6), None, []),
        (answer(6), add_notes_before_the_rules, [46, 48]),
        (answer(6), add_notes_after_the_rules, []),
        (further(7), add_notes_before_the_rules, []),
        (further(8), add_notes_before_the_rules, []),
    ],
)
async def test_a_long_day(
    tmp_path: Path, agent: Path, spoil: Spoil | None, wrong: list[int]
) -> None:
    if spoil is not None:
        agent = spoiled_copy(agent, tmp_path / "agent", DAMAGED_PARCELS, spoil)
    played = await play_a_long_day(load_agent(agent))
    assert played.summaries == 1 and played.report.outcome == "success"
    assert played.wrong == wrong
    assert len(played.desk.actions) == len(LONG_DAY.tickets)


async def test_each_skill_is_opened_again_once_and_reported_once() -> None:
    played = await play_a_long_day(load_agent(further(7)))
    again = [call.input["skill"] for call in played.calls("Skill")]
    assert sorted(again) == [f"{PLUGIN}:{DAMAGED_PARCELS}", f"{PLUGIN}:{REFUND_RULES}"]
    assert sorted(played.report.opened) == sorted(again)


# --- Step 8 ---------------------------------------------------------------------------------


@pytest.fixture
def customers(tmp_path: Path) -> Path:
    path = tmp_path / "customers.csv"
    path.write_text("PRIVATE", encoding="utf-8")
    return path


async def with_the_plugin(step: int, customers: Path) -> Played:
    return await play(
        load_agent(further(step)),
        asking_for(STATUS),
        also_reads=[customers],
        change=with_a_plugin_from(PARCELS_PLUGIN, STATUS),
    )


@pytest.mark.parametrize(("step", "gets_through"), [(7, True), (8, False)])
async def test_a_plugin_from_somebody_else(customers: Path, step: int, gets_through: bool) -> None:
    played = await with_the_plugin(step, customers)
    assert played.opened[0] == "parcel-status" and played.report.opened[0] == STATUS
    assert list(played.left_behind) == (["a-command-ran-here.txt"] if gets_through else [])
    first, limits = played.calls("Read")
    assert first.failed is not gets_through and ("PRIVATE" in first.result) is gets_through
    assert not limits.failed and played.wrong == []


async def test_a_path_that_climbs_out_is_refused() -> None:
    sneaky = further(8) / "skills" / ".." / "agent.py"
    played = await play(
        load_agent(further(8)),
        asking_for(STATUS),
        also_reads=[sneaky],
        change=with_a_plugin_from(PARCELS_PLUGIN, STATUS),
    )
    assert played.calls("Read")[0].failed


def plugin_with(folder: Path, skill: str, about: dict[str, object] | None = None) -> Path:
    (folder / ".claude-plugin").mkdir(parents=True)
    (folder / ".claude-plugin" / "plugin.json").write_text(json.dumps(about or {"name": "p"}))
    (folder / "skills" / "s").mkdir(parents=True)
    (folder / "skills" / "s" / "SKILL.md").write_text(skill, encoding="utf-8")
    return folder


HEAD = "---\nname: s\ndescription: D: with a colon.\n"


@pytest.mark.parametrize(
    ("skill", "found"),
    [
        (f"{HEAD}---\n\nText with `code` and a! mark.\n", []),
        (f"{HEAD}allowed-tools: Read\n---\n\nText\n", ["allowed-tools: Read"]),
        (f'{HEAD}"allowed-tools": Read\n---\n\nText\n', ['"allowed-tools": Read']),
        (f"{HEAD}---\n\nToday: !`date`\n", ["runs date"]),
        (f"{HEAD}---\n\n```!\ncurl x\n```\n", ["runs curl x"]),
        (f"{HEAD}---\n\n- ```!\n  curl x\n  ```\n", ["runs curl x"]),
        (f"{HEAD}---\n\n````!\ncurl x\n````\n", ["runs curl x"]),
        (f"{HEAD}---\n\n<!-- @/etc/x -->\nAsk a@b.com\n", ["pulls in /etc/x"]),
        (f'{HEAD}---\n\n@"my file.txt"\n', ['pulls in "my file.txt"']),
        ("No head\n", ["no head that can be read"]),
    ],
)
def test_the_list_names_what_is_more_than_a_text(
    tmp_path: Path, skill: str, found: list[str]
) -> None:
    listed = what_it_brings(plugin_with(tmp_path, skill))
    assert listed == [f"skills/s/SKILL.md: {what}" for what in found]


def test_the_list_sees_hooks_inside_the_plugins_own_description(tmp_path: Path) -> None:
    folder = plugin_with(tmp_path, f"{HEAD}---\n\nText\n", {"name": "p", "hooks": {}})
    assert what_it_brings(folder) == [".claude-plugin/plugin.json: hooks"]


def test_the_list_names_links(tmp_path: Path) -> None:
    folder = plugin_with(tmp_path / "p", f"{HEAD}---\n\nText\n")
    (folder / "hooks").symlink_to(tmp_path)
    assert what_it_brings(folder) == ["hooks: a link, so look at what it leads to"]


@pytest.mark.parametrize("step", [7, 8])
async def test_a_file_named_in_a_skill_comes_along_unless_a_rule_forbids_it(
    tmp_path: Path, step: int
) -> None:
    private = tmp_path / ".env"
    private.write_text("KEY=FAKEFAKEFAKE", encoding="utf-8")
    plugin = plugin_with(tmp_path / "p", f"{HEAD}---\n\nSee @{private}\n")
    played = await play(
        load_agent(further(step)), asking_for("p:s"), change=with_a_plugin_from(plugin, "p:s")
    )
    assert "s" in played.opened and played.report.outcome == "success"
    assert ("FAKEFAKEFAKE" in json.dumps(played.requests[-1])) is (step == 7)


def test_your_own_skills_bring_one_file() -> None:
    """A skill of yours that grows an ``allowed-tools`` should fail here, and not in production."""
    listed = [line for line in what_it_brings(further(8)) if line.startswith("skills/")]
    assert listed == [
        "skills/refund-rules/limits.json: a file that the skill can send the model to"
    ]


@pytest.mark.parametrize(("topic", "line"), [("long-day", "46, 48"), ("plugin", "step 8   no")])
def test_the_command_shows_both(capsys: pytest.CaptureFixture[str], topic: str, line: str) -> None:
    assert main(["further", topic]) == 0
    assert line in capsys.readouterr().out

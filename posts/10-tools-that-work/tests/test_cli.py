"""The `lesson` command. The jobs themselves are played in the other tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools_that_work.cli import WORKBENCH, main
from tools_that_work.load import LAST_STEP, answer


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / "tests" / "steps").mkdir(parents=True)
    return tmp_path


def test_start_makes_your_copy_and_never_overwrites_it(folder: Path) -> None:
    assert main(["start"], root=folder) == 0
    mine = folder / WORKBENCH
    assert mine.read_text() == answer(0).read_text()
    mine.write_text("my work")
    with pytest.raises(SystemExit, match="already there"):
        main(["start"], root=folder)
    assert mine.read_text() == "my work"


@pytest.mark.parametrize("command", [["run"], ["check", "1"]])
def test_without_a_copy_it_says_how_to_make_one(folder: Path, command: list[str]) -> None:
    with pytest.raises(SystemExit, match="lesson start"):
        main(command, root=folder)


def test_a_copy_that_does_not_load_is_one_line(folder: Path) -> None:
    main(["start"], root=folder)
    (folder / WORKBENCH).write_text("def run(:")
    with pytest.raises(SystemExit, match="can't be loaded: SyntaxError"):
        main(["check", "6"], root=folder)


def test_tools_that_fail_when_they_are_made_are_one_line(folder: Path) -> None:
    main(["start"], root=folder)
    (folder / WORKBENCH).write_text("def rooms_server(system, member):\n    return nothing\n")
    with pytest.raises(SystemExit, match="can't be loaded: NameError"):
        main(["check", "4"], root=folder)


def test_outside_the_folder_it_says_where_to_go(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="posts/10-tools-that-work"):
        main(["steps"], root=tmp_path)


def test_run_puts_the_calendar_next_to_what_was_said(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--answer", "0", "--calls"]) == 0
    printed = capsys.readouterr().out
    assert "Team lunch: booked" in printed
    assert "ON THE WRONG DAY: APRIL 3" in printed
    assert "ERROR 422" in printed
    assert "played by a script" in printed


def test_a_second_run_shows_what_was_booked_again(capsys: pytest.CaptureFixture[str]) -> None:
    for step, is_double in ((0, True), (LAST_STEP, False)):
        assert main(["run", "--answer", str(step), "--job", "easy", "--twice"]) == 0
        assert ("BOOKED 2 TIMES" in capsys.readouterr().out) is is_double


def test_tools_prints_what_the_model_is_told(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["tools", "--answer", str(LAST_STEP)]) == 0
    printed = capsys.readouterr().out
    assert "find_free_rooms: Find the rooms" in printed
    assert '"description": "YYYY-MM-DD, like 2027-03-31"' in printed
    assert "member:" not in printed


@pytest.mark.parametrize("step", range(1, LAST_STEP + 1))
def test_every_step_changes_something(step: int, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["answer", str(step)]) == 0
    assert f"+++ step_{step}.py" in capsys.readouterr().out

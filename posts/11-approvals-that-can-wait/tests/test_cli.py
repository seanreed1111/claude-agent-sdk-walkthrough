"""The `lesson` command. The jobs themselves are played in the other tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from approvals_that_wait.cli import WORKBENCH, main
from approvals_that_wait.load import LAST_STEP, answer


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


def test_a_copy_without_one_of_the_functions_is_one_line(folder: Path) -> None:
    main(["start"], root=folder)
    (folder / WORKBENCH).write_text("async def start(office, mail):\n    pass\n")
    with pytest.raises(SystemExit, match="it has no function resume"):
        main(["check", "4"], root=folder)


def test_outside_the_folder_it_says_where_to_go(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="posts/11-approvals-that-can-wait"):
        main(["steps"], root=tmp_path)


def test_run_puts_the_money_next_to_what_was_said(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--answer", "1"]) == 0
    printed = capsys.readouterr().out
    assert "Mon Mar 1   Bank:  40.00 USD paid for C-04" in printed
    assert "Owner: The agent wants to pay invoice L-31" in printed
    assert "- W-17, Webworks: paid" in printed
    assert "PAID $120,000 INSTEAD OF $1,200" in printed
    assert "played by a script" in printed


def test_run_names_what_a_person_has_to_check(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--answer", str(LAST_STEP), "--job", "crash"]) == 0
    assert "For a person to check" in capsys.readouterr().out


@pytest.mark.parametrize("step", range(1, LAST_STEP + 1))
def test_every_step_changes_something(step: int, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["answer", str(step)]) == 0
    assert f"+++ step_{step}.py" in capsys.readouterr().out

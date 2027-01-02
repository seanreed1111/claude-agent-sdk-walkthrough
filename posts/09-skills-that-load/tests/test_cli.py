"""The `lesson` command. The jobs themselves are played in the other tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from skills_that_load.cli import WORKBENCH, main
from skills_that_load.load import LAST_STEP, answer


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / "tests" / "steps").mkdir(parents=True)
    return tmp_path


def test_start_copies_the_agent_with_its_skills_and_never_overwrites(folder: Path) -> None:
    assert main(["start"], root=folder) == 0
    mine = folder / WORKBENCH
    assert (mine / "agent.py").read_text() == (answer(0) / "agent.py").read_text()
    assert (mine / "skills" / "refund-rules" / "SKILL.md").exists()
    (mine / "agent.py").write_text("my work")
    with pytest.raises(SystemExit, match="already there"):
        main(["start"], root=folder)
    assert (mine / "agent.py").read_text() == "my work"


@pytest.mark.parametrize("command", [["run"], ["check", "1"]])
def test_without_a_copy_it_says_how_to_make_one(folder: Path, command: list[str]) -> None:
    with pytest.raises(SystemExit, match="lesson start"):
        main(command, root=folder)


def test_a_copy_that_does_not_load_is_one_line(folder: Path) -> None:
    main(["start"], root=folder)
    (folder / WORKBENCH / "agent.py").write_text("def run(:")
    with pytest.raises(SystemExit, match="can't be loaded: SyntaxError"):
        main(["check", "6"], root=folder)


def test_outside_the_folder_it_says_where_to_go(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="posts/09-skills-that-load"):
        main(["steps"], root=tmp_path)


def test_run_puts_what_happened_next_to_what_was_said(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--answer", "0"]) == 0
    printed = capsys.readouterr().out
    assert "I followed the guidelines" in printed
    assert printed.count("WRONG") == 4
    assert "played by a script" in printed


@pytest.mark.parametrize("step", range(1, LAST_STEP + 1))
def test_every_step_changes_something(step: int, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["answer", str(step)]) == 0
    assert f"+++ step_{step}/" in capsys.readouterr().out

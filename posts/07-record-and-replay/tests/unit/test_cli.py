from __future__ import annotations

import pytest

from dep_doctor.cli import _parser
from dep_doctor.fix import make_brief
from dep_doctor.guards import Guard
from dep_doctor.tools import one_line


def test_the_brief_comes_from_the_command_line() -> None:
    brief = make_brief(["requests=2.34.2", "jinja2==3.1.6"], None)
    assert [(g.package, g.version) for g in brief.goals] == [
        ("requests", "2.34.2"),
        ("jinja2", "3.1.6"),
    ]
    assert brief.may_edit_code is None
    assert make_brief(["a=1"], "yes").may_edit_code is True
    assert make_brief(["a=1"], "no").may_edit_code is False


@pytest.mark.parametrize("goal", ["requests", "requests=", "=1.0", "requests=latest"])
def test_a_vague_goal_is_refused(goal: str) -> None:
    with pytest.raises(SystemExit, match="--set"):
        make_brief([goal], None)


def test_guards_are_on_unless_switched_off() -> None:
    args = _parser().parse_args(["fix", ".", "--set", "a=1"])
    assert args.without == []
    args = _parser().parse_args(["fix", ".", "--set", "a=1", "--without", "review"])
    assert args.without == [Guard.REVIEW]


def test_text_from_a_model_is_printed_on_one_line() -> None:
    assert one_line("fine\n\x1b[2Jrefused\tEdit") == "fine [2Jrefused Edit"

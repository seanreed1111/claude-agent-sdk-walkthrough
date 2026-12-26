"""The try counter for a supervisor's calls."""

from __future__ import annotations

from pathlib import Path

from dep_doctor.contracts import Upgrade
from dep_doctor.desk import Desk
from dep_doctor.handoffs import Tries


def make_desk(*packages: str) -> Desk:
    return Desk(Path("."), [Upgrade(package=p, pinned="1.0", target="2.0") for p in packages])


def test_the_third_bad_call_closes_the_role_for_good() -> None:
    desk = make_desk("a")
    tries = Tries(desk, max_tries=3)
    assert "wrong" in str(tries.check("security", "wrong"))
    assert "wrong" in str(tries.check("security", "wrong"))
    assert "No more tries" in str(tries.check("security", "wrong"))
    assert "No more tries" in str(tries.check("security", None))
    assert desk.closed == {"security"}
    assert tries.check("changes", None) is None


def test_a_good_call_starts_the_count_again() -> None:
    tries = Tries(make_desk("a"), max_tries=2)
    assert tries.check("security", "wrong") and tries.check("security", None) is None
    assert "wrong" in str(tries.check("security", "wrong"))


def test_bad_calls_for_several_packages_in_one_turn_are_one_try_each() -> None:
    desk = make_desk("a", "b", "c")
    tries = Tries(desk, max_tries=3)
    for _ in range(3):
        tries.check("security", "wrong")
    assert not desk.closed

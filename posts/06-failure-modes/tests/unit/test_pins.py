from __future__ import annotations

import pytest

from dep_doctor.pins import PinsUnreadable, parse_pin, read_pins


def test_reads_exact_pins_only() -> None:
    text = """
[project]
dependencies = ["Jinja2==3.0.3", "requests[socks]==2.31.0", "click>=8", "idna==3.*"]
"""
    pins = read_pins(text)
    assert {name: pin.version for name, pin in pins.items()} == {
        "jinja2": "3.0.3",
        "requests": "2.31.0",
    }
    assert pins["requests"].entry == "requests[socks]==2.31.0"


@pytest.mark.parametrize(
    "text",
    [
        "[project",
        '[project]\ndependencies = ["=="]',
        "project = 1",
        "[project]\ndependencies = 1",
        "[project]\ndependencies = [1]",
    ],
)
def test_unreadable_files_raise(text: str) -> None:
    with pytest.raises(PinsUnreadable):
        read_pins(text)


def test_a_range_is_not_a_pin() -> None:
    assert parse_pin("click>=8,<9") is None


def test_a_file_without_dependencies_has_no_pins() -> None:
    assert read_pins("[tool.x]\na = 1\n") == {}

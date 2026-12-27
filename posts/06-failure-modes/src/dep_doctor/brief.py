"""Does a change stay inside the request? Pure functions over text, with no agent in sight."""

from __future__ import annotations

import tomllib
from pathlib import PurePosixPath
from typing import Any

from packaging.utils import canonicalize_name

from dep_doctor.contracts import Brief
from dep_doctor.pins import PinsUnreadable, parse_pin, read_dependencies, read_pins

PINS = "pyproject.toml"


def change_problem(brief: Brief, path: str, before: str, after: str) -> str | None:
    """Why the brief doesn't cover this change, or ``None``.

    ``before`` is always the file as the job started, so going back is never a problem.
    """
    if before == after:
        return None
    if path == PINS:
        return _pins_problem(brief, before, after)
    if PurePosixPath(path).suffix != ".py":
        return f"the brief doesn't cover {path}"
    if "tests" in PurePosixPath(path).parts or PurePosixPath(path).name.startswith("test_"):
        return "the tests decide whether the work is right, so they stay as they are"
    if brief.may_edit_code is None:
        return "nobody has decided yet whether the code may change. Ask with the ask_owner tool"
    return None if brief.may_edit_code else "the brief says that the code stays as it is"


def _pins_problem(brief: Brief, before: str, after: str) -> str | None:
    wanted: dict[str, str] = {canonicalize_name(goal.package): goal.version for goal in brief.goals}
    try:
        old_entries, new_entries = read_dependencies(before), read_dependencies(after)
        if _without_dependencies(before) != _without_dependencies(after):
            return f"only the pins in {PINS} may change"
        if len(old_entries) != len(new_entries):
            return "the brief doesn't add or remove dependencies"
        for old_entry, new_entry in zip(old_entries, new_entries, strict=True):
            if old_entry == new_entry:
                continue
            old = parse_pin(old_entry)
            if old is None or old.name not in wanted:
                return f"the brief doesn't mention {old.name if old else 'that dependency'}"
            if new_entry != old_entry.replace(old.version, wanted[old.name]):
                return f"the brief asks for {old.name} {wanted[old.name]}, and nothing else"
    except PinsUnreadable:
        return f"that would break {PINS}"
    return None


def _without_dependencies(text: str) -> dict[str, Any]:
    data = tomllib.loads(text)
    data.get("project", {}).pop("dependencies", None)
    return data


def unmet_goals(brief: Brief, pins_text: str) -> list[str]:
    """The goals that the file doesn't show yet."""
    try:
        pins = read_pins(pins_text)
    except PinsUnreadable:
        return [f"{PINS} can't be read any more"]
    unmet = []
    for goal in brief.goals:
        pin = pins.get(canonicalize_name(goal.package))
        if pin is None or pin.version != goal.version:
            now = pin.version if pin else "missing"
            unmet.append(f"{goal.package} is {now}, and the brief asks for {goal.version}")
    return unmet

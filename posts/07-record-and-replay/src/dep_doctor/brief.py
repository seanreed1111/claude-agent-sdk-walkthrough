"""Does a change stay inside the request? Pure functions over text, with no agent in sight."""

from __future__ import annotations

import fnmatch
from pathlib import PurePosixPath

from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from dep_doctor.contracts import Brief
from dep_doctor.pins import PinsUnreadable, parse_pin, read_dependencies, read_pins, repeated_pins

PINS = "pyproject.toml"
TEST_FOLDERS = {"test", "tests"}
TEST_FILES = ("test_*.py", "*_test.py", "conftest.py")


def brief_problem(brief: Brief, pins_text: str) -> str | None:
    """Why this request could never be met, checked before any money is spent."""
    try:
        pins, repeated = read_pins(pins_text), repeated_pins(pins_text)
    except PinsUnreadable as exc:
        return f"can't read {PINS}: {exc}"
    names = [canonicalize_name(goal.package) for goal in brief.goals]
    for name, goal in zip(names, brief.goals, strict=True):
        try:
            Version(goal.version)
        except InvalidVersion:
            return f"{goal.version} is not a version"
        if names.count(name) > 1:
            return f"{name} is named twice"
        if name not in pins:
            return f"{name} is not an exact == pin in [project].dependencies"
        if name in repeated:
            return f"{name} is pinned in more than one place, so this needs a person"
    return None


def change_verdict(brief: Brief, path: str, before: str, after: str) -> str:
    """The same question as ``change_problem``, answered with one word for a program."""
    if change_problem(brief, path, before, after) is None:
        return "covered"
    # The same change would be fine if the owner had said yes: then a decision is missing.
    if brief.may_edit_code is None:
        allowed = brief.model_copy(update={"may_edit_code": True})
        if change_problem(allowed, path, before, after) is None:
            return "undecided"
    return "unasked"


def change_problem(brief: Brief, path: str, before: str, after: str) -> str | None:
    """Why the brief doesn't cover this change, or ``None``.

    ``before`` is always the file as the job started, so going back is never a problem.
    """
    if before == after:
        return None
    if path == PINS:
        return _pins_problem(brief, before, after)
    file = PurePosixPath(path)
    if file.suffix != ".py":
        return f"the brief doesn't cover {path}"
    if TEST_FOLDERS & set(file.parts[:-1]) or any(
        fnmatch.fnmatch(file.name, p) for p in TEST_FILES
    ):
        return "the tests decide whether the work is right, so they stay as they are"
    if brief.may_edit_code is None:
        return "nobody has decided yet whether the code may change. Ask with the ask_owner tool"
    return None if brief.may_edit_code else "the brief says that the code stays as it is"


def _pins_problem(brief: Brief, before: str, after: str) -> str | None:
    wanted: dict[str, str] = {canonicalize_name(goal.package): goal.version for goal in brief.goals}
    expected = before
    try:
        old_entries, new_entries = read_dependencies(before), read_dependencies(after)
        if len(old_entries) != len(new_entries):
            return "the brief doesn't add or remove dependencies"
        for old_entry, new_entry in zip(old_entries, new_entries, strict=True):
            if old_entry == new_entry:
                continue
            old = parse_pin(old_entry)
            if old is None or old.name not in wanted:
                return f"the brief doesn't mention {old.name if old else 'that dependency'}"
            name, _, rest = old_entry.partition("==")
            if new_entry != f"{name}=={rest.replace(old.version, wanted[old.name], 1)}":
                return f"the brief asks for {old.name} {wanted[old.name]}, and nothing else"
            for quote in "\"'":
                expected = expected.replace(
                    f"{quote}{old_entry}{quote}", f"{quote}{new_entry}{quote}"
                )
    except PinsUnreadable:
        return f"that would break {PINS}"
    # Rebuild the file from the allowed changes alone. Any other difference is one too many.
    return None if after == expected else f"only the pins in {PINS} may change"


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
            unmet.append(f"{goal.package} isn't at {goal.version} yet")
    return unmet

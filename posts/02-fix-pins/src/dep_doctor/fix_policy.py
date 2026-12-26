"""What the fixing agent may do: read the project, and raise planned pins. Nothing else.

``path_policy`` from post 1 judges a call by its path. That isn't enough for an edit:
the right file with the wrong change is still wrong. So ``edit_policy`` works out what
the file would say after the edit, and allows only the versions the plan allows.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dep_doctor.permissions import path_policy
from dep_doctor.pins import Pin, PinsUnreadable, parse_pin, read_dependencies
from dep_doctor.plan import UpgradePlan
from dep_doctor.tools import CHECKS_TOOL

FIX_TOOLS = ("Read", "Glob", "Edit")


def fix_policy(
    project_dir: Path, plan: UpgradePlan, tool_name: str, tool_input: dict[str, Any]
) -> str | None:
    """Return a reason to deny this tool call, or ``None`` to let it through."""
    if tool_name == "Edit":
        return edit_policy(project_dir, plan, tool_input)
    if tool_name == CHECKS_TOOL:
        return None
    return path_policy(project_dir, tool_name, tool_input)


def edit_policy(project_dir: Path, plan: UpgradePlan, tool_input: dict[str, Any]) -> str | None:
    """Deny any edit that does more than move planned pins within their range."""
    target = project_dir.resolve() / "pyproject.toml"
    if (project_dir / str(tool_input.get("file_path", ""))).resolve() != target:
        return "only the project's own pyproject.toml may be edited"

    before = target.read_bytes().decode("utf-8")
    old, new = str(tool_input.get("old_string", "")), str(tool_input.get("new_string", ""))
    count = before.count(old) if old else 0
    if count == 0:
        return "old_string must match text in pyproject.toml exactly"
    if count > 1 and not tool_input.get("replace_all"):
        return "old_string matches more than once; include the package name"
    return unplanned_change(before, before.replace(old, new), plan)


def unplanned_change(before: str, after: str, plan: UpgradePlan) -> str | None:
    """Say what differs beyond planned version changes, or ``None`` if nothing does."""
    try:
        old_entries, new_entries = read_dependencies(before), read_dependencies(after)
        if len(old_entries) != len(new_entries):
            return "dependencies may not be added or removed"
        pairs = [
            (parse_pin(old), parse_pin(new))
            for old, new in zip(old_entries, new_entries, strict=True)
        ]
    except PinsUnreadable as exc:
        return f"the edit would break pyproject.toml ({exc})"

    expected = before
    for old, new in pairs:
        if old == new:
            continue
        if old is None or new is None or not _only_version_differs(old, new):
            return "only the version number of an exact == pin may change"
        upgrade = plan.find(old.name)
        if upgrade is None:
            return f"{old.name} is not in the upgrade plan"
        if not upgrade.allows(new.version):
            return (
                f"{old.name} may be {upgrade.pinned}, or a release above it "
                f"up to {upgrade.ceiling}; {new.version} is not allowed"
            )
        quoted = [f"{quote}{old.entry}{quote}" for quote in ('"', "'")]
        if sum(expected.count(entry) for entry in quoted) != 1:
            return f"{old.entry} is written in more than one place"
        for entry in quoted:
            expected = expected.replace(entry, entry.replace(old.entry, new.entry))
    # Rebuild the file from the allowed changes alone. Any other difference, down to a
    # comment, means the edit did something we didn't approve.
    if expected != after:
        return "the edit may change planned version numbers and nothing else"
    return None


def _only_version_differs(old: Pin, new: Pin) -> bool:
    name, _, rest = old.entry.partition("==")
    return new.entry == f"{name}=={rest.replace(old.version, new.version, 1)}"

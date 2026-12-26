"""Reads the exact pins (``name==version``) in a project's ``pyproject.toml``."""

from __future__ import annotations

import tomllib

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from dep_doctor.contracts import Upgrade
from dep_doctor.sources import PackageIndex, SourceNotFound


class PinsUnreadable(Exception):
    """The text is not a ``pyproject.toml`` whose dependencies we can read."""


def read_pins(text: str) -> dict[str, str]:
    """The exact pins in ``[project].dependencies``: normalized name to version."""
    try:
        entries = tomllib.loads(text).get("project", {}).get("dependencies", [])
        requirements = [Requirement(entry) for entry in entries]
    except (ValueError, AttributeError, TypeError) as exc:
        raise PinsUnreadable(str(exc)) from exc
    pins: dict[str, str] = {}
    for requirement in requirements:
        match list(requirement.specifier):
            case [only] if only.operator == "==" and not only.version.endswith(".*"):
                pins[canonicalize_name(requirement.name)] = str(Version(only.version))
    return pins


async def find_upgrades(text: str, index: PackageIndex) -> list[Upgrade]:
    """Every pin that is behind the newest release. Ordinary code: no agent needed."""
    upgrades: list[Upgrade] = []
    for name, pinned in read_pins(text).items():
        try:
            latest = await index.latest_version(name)
            if Version(latest) > Version(pinned):
                upgrades.append(Upgrade(package=name, pinned=pinned, target=latest))
        except (SourceNotFound, InvalidVersion):
            continue  # a private package or a version we can't compare: nothing to review
    return upgrades

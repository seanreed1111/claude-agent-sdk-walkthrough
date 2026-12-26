"""Reads the exact pins (``name==version``) in a project's ``pyproject.toml``."""

from __future__ import annotations

import tomllib
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name


class PinsUnreadable(Exception):
    """The text is not a ``pyproject.toml`` whose dependencies we can read."""


@dataclass(frozen=True)
class Pin:
    name: str  # normalized, so "Jinja2" and "jinja2" are the same package
    version: str
    entry: str  # the dependency exactly as written, for example "requests[socks]==2.31.0"


def _load(text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PinsUnreadable(f"not valid TOML: {exc}") from exc


def read_dependencies(text: str) -> list[str]:
    """Every entry of ``[project].dependencies``, exactly as written."""
    project = _load(text).get("project", {})
    entries = project.get("dependencies", []) if isinstance(project, dict) else None
    if not isinstance(entries, list) or not all(isinstance(entry, str) for entry in entries):
        raise PinsUnreadable("[project].dependencies is not a list of strings")
    return entries


def parse_pin(entry: str) -> Pin | None:
    """The pin in one dependency entry, or ``None`` if it isn't an exact ``==`` pin."""
    try:
        requirement = Requirement(entry)
    except InvalidRequirement as exc:
        raise PinsUnreadable(f"not a valid dependency: {entry!r}") from exc
    specifiers = list(requirement.specifier)
    if len(specifiers) != 1 or specifiers[0].operator != "==":
        return None
    version = specifiers[0].version
    if version.endswith(".*"):
        return None
    return Pin(canonicalize_name(requirement.name), version, entry)


def read_pins(text: str) -> dict[str, Pin]:
    """The exact pins in ``[project].dependencies``, by normalized name."""
    pins = (parse_pin(entry) for entry in read_dependencies(text))
    return {pin.name: pin for pin in pins if pin is not None}


def repeated_pins(text: str) -> set[str]:
    """Packages pinned with ``==`` in more than one place, anywhere in the file.

    For example once per Python version, or again in an optional group or a
    ``[tool.uv]`` override. Raising one of them and not the others isn't safe to
    automate, and the project's tests may cover only one.
    """
    names: Counter[str] = Counter()
    for value in _strings(_load(text)):
        try:
            pin = parse_pin(value)
        except PinsUnreadable:
            continue  # just some other string
        if pin is not None:
            names[pin.name] += 1
    return {name for name, count in names.items() if count > 1}


def _strings(node: object) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)

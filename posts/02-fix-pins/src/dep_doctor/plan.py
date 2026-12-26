"""Turns a validated audit report into a short list of allowed upgrades.

The report came out of a model, so nothing in it is taken on trust. The pins are read
from the project again, the ceiling comes from PyPI, and only fields with a checkable
shape (names, versions, advisory ids, severity) go on to the agent that can edit.
"""

from __future__ import annotations

import re

from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version
from pydantic import BaseModel, ConfigDict

from dep_doctor.models import AuditReport, Severity
from dep_doctor.pins import read_pins, repeated_pins
from dep_doctor.pypi import PackageIndex, PackageIndexError

# Exact shapes, so a sentence dressed up as an id can't get through.
ADVISORY_ID = re.compile(
    r"GHSA(-[23456789cfghjmpqrvwx]{4}){3}|CVE-\d{4}-\d{4,7}|PYSEC-\d{4}-\d{1,5}"
)
_RANK: dict[Severity, int] = {"critical": 0, "high": 1, "medium": 2, "low": 3, "none": 4}


class Upgrade(BaseModel):
    """One pin the agent may raise, and how far."""

    model_config = ConfigDict(frozen=True)

    name: str
    pinned: str
    ceiling: str
    severity: Severity
    advisories: list[str]

    def allows(self, version: str) -> bool:
        """True for the original version, or a release above it up to the ceiling."""
        try:
            candidate = Version(version)
        except InvalidVersion:
            return False
        if candidate == Version(self.pinned):
            return True
        is_release = not candidate.is_prerelease and candidate.local is None
        return is_release and Version(self.pinned) < candidate <= Version(self.ceiling)


class UpgradePlan(BaseModel):
    """Everything the editing agent is allowed to change."""

    upgrades: list[Upgrade]
    skipped: list[str]  # one line per finding we could not plan, for the user

    def find(self, name: str) -> Upgrade | None:
        return next((u for u in self.upgrades if u.name == name), None)


async def make_plan(report: AuditReport, pyproject: str, index: PackageIndex) -> UpgradePlan:
    """Check each finding against the project's real pins and PyPI's real versions."""
    pins, repeated = read_pins(pyproject), repeated_pins(pyproject)
    upgrades: dict[str, Upgrade] = {}
    skipped: list[str] = []
    for finding in report.findings:
        name = canonicalize_name(finding.name)
        pin = pins.get(name)
        if pin is None:
            skipped.append(f"{name}: not an exact pin in pyproject.toml")
            continue
        if name in repeated:
            skipped.append(f"{name}: pinned in more than one place")
            continue
        if pin.version != finding.pinned:
            skipped.append(f"{name}: pinned at {pin.version}, but the report says {finding.pinned}")
            continue
        try:
            ceiling = await index.latest_version(name)
            newest, current = Version(ceiling), Version(pin.version)
        except (PackageIndexError, InvalidVersion) as exc:
            skipped.append(f"{name}: {exc}")
            continue
        if newest <= current or newest.is_prerelease:
            skipped.append(f"{name}: no newer release on PyPI")
            continue
        upgrades[name] = Upgrade(
            name=name,
            pinned=pin.version,
            ceiling=ceiling,
            severity=finding.severity,
            advisories=[a for a in finding.advisories if ADVISORY_ID.fullmatch(a)],
        )
    ranked = sorted(upgrades.values(), key=lambda u: _RANK[u.severity])
    return UpgradePlan(upgrades=ranked, skipped=skipped)

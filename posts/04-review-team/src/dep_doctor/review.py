"""What the evidence supports, and whether a review stays within it."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from packaging.utils import canonicalize_name

from dep_doctor.contracts import (
    Action,
    ChangesReport,
    Decision,
    Failed,
    Lost,
    Review,
    SecurityReport,
    Severity,
    UsageReport,
)
from dep_doctor.desk import Desk

# From boldest to most careful.
CAUTION: tuple[Action, ...] = ("upgrade", "change_code_first", "hold")


def boldest_action(desk: Desk, package: str) -> Action:
    """The boldest action the filed reports support. A missing report supports none."""
    match desk.latest("changes", package):
        case ChangesReport(breaking=[]):
            return "upgrade"
        case ChangesReport():
            pass
        case _:
            return "hold"
    match desk.latest("usage", package):
        case UsageReport(uses=[]):
            return "upgrade"
        case UsageReport():
            return "change_code_first"
        case _:
            return "hold"


def known_severity(desk: Desk, package: str) -> Severity | Literal["unknown"]:
    match desk.latest("security", package):
        case SecurityReport(severity=severity):
            return severity
        case _:
            return "unknown"  # not "none": nobody looked, or nobody could


def review_problem(review: Review, desk: Desk) -> str | None:
    """Why this review can't be accepted, in words for the supervisor, or ``None``."""
    decided = [canonicalize_name(d.package) for d in review.decisions]
    if sorted(decided) != sorted(desk.upgrades):
        return f"decide on each of these exactly once: {', '.join(desk.upgrades)}"
    for package, decision in zip(decided, review.decisions, strict=True):
        for role in ("security", "changes"):
            if desk.latest(role, package) is None and role not in desk.closed:
                return f"nobody has asked the {role} specialist about {package} yet"
        boldest = boldest_action(desk, package)
        if CAUTION.index(decision.action) < CAUTION.index(boldest):
            return f"{package}: the reports don't support {decision.action!r}, only {boldest!r}"
        severity = known_severity(desk, package)
        if decision.severity != severity:
            return f"{package}: severity is {severity!r} according to the security report"
    return None


def decide(desk: Desk) -> Review:
    """The review a program can write by itself once the reports are data."""
    return Review(
        decisions=[
            Decision(
                package=package,
                action=boldest_action(desk, package),
                severity=known_severity(desk, package),
                because=_because(desk, package),
            )
            for package in desk.upgrades
        ]
    )


def _because(desk: Desk, package: str) -> str:
    changes, usage = desk.latest("changes", package), desk.latest("usage", package)
    match changes, usage:
        case None, _:
            return "Nobody read its changelog."
        case (Failed() | Lost()) as failure, _:
            return f"No changes report ({failure.kind}): a person has to read the changelog."
        case ChangesReport(breaking=[]), _:
            return "Its changelog lists nothing that breaks existing code."
        case _, UsageReport(uses=[]):
            return "Its breaking changes touch none of this project's code."
        case _, UsageReport(uses=uses):
            return f"{len(uses)} line(s) of this project use something that changed."
        case _, (Failed() | Lost()) as failure:
            return f"No usage report ({failure.kind}): the affected code is unknown."
        case _:
            return "Nobody looked at what this project uses."


def print_review(review: Review, desk: Desk, out: Callable[[str], None]) -> None:
    """The review, plus what the program itself has on file for each package."""
    out("\nReview")
    for decision in review.decisions:
        upgrade = desk.upgrades[canonicalize_name(decision.package)]
        out(
            f"  {upgrade.package:<10} {upgrade.pinned} -> {upgrade.target}: "
            f"{decision.action} (severity {decision.severity})"
        )
        out(f"      {decision.because}")
        on_file = _because(desk, upgrade.package)
        if on_file != decision.because:
            out(f"      on file: {on_file}")
        usage = desk.latest("usage", upgrade.package)
        if isinstance(usage, UsageReport):
            for use in usage.uses:
                out(f"      {use.file}:{use.line}: {use.code}")
        for role in ("security", "changes", "usage"):
            outcome = desk.latest(role, upgrade.package)
            if isinstance(outcome, Failed | Lost):
                out(f"      {role}: {outcome.kind}: {outcome.detail}")

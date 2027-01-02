"""What a run hands back to the program that started it."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Report:
    answer: str
    outcome: str  # the ResultMessage's subtype, or "skills missing"
    opened: tuple[str, ...] = ()  # like desk:refund-rules, once each, in order
    missing: tuple[str, ...] = ()  # the skills that the model was never offered

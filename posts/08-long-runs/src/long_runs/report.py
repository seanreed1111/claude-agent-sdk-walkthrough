"""What a run hands back to the program that started it."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Compaction:
    """One moment at which the older part of the conversation became a summary."""

    trigger: str  # "auto" or "manual"
    tokens_before: int
    tokens_after: int


@dataclass(frozen=True)
class Report:
    answer: str
    outcome: str  # the ResultMessage's subtype
    compactions: tuple[Compaction, ...] = ()
    kept_in_doubt: tuple[str, ...] = ()  # going further: not deleted, because words were missing

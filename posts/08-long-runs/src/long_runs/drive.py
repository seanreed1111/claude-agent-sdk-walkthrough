"""The shared drive that the agent cleans up. It lives in memory, so nothing real is deleted.

The drive writes down every decision. That makes it the system of record: whatever the agent
remembers or forgets, the drive knows what was done.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol

FILE = "report-final-v2.pdf 412 KB; "


@dataclass(frozen=True)
class Folder:
    name: str
    project: str
    last_opened: date
    note: str = ""
    listing_characters: int = 2_000

    def describe(self) -> str:
        """What the agent gets to read: four short facts and a long list of files."""
        files = (FILE * (self.listing_characters // len(FILE) + 1))[: self.listing_characters]
        return (
            f"Folder: {self.name}\nProject: {self.project}\n"
            f"Last opened: {self.last_opened.isoformat()}\nNote: {self.note or '-'}\nFiles: {files}"
        )


@dataclass(frozen=True)
class Decision:
    folder: str
    verdict: Literal["deleted", "kept"]
    reason: str = ""


class NoSuchFolder(LookupError):
    """There is no folder of that name, or it's gone."""


class SharedDrive(Protocol):
    """What the agent and its guard need from a drive. A real one would be behind an API."""

    @property
    def decisions(self) -> Sequence[Decision]: ...

    def names(self) -> list[str]:
        """Every folder that is still there."""
        ...

    def folder(self, name: str) -> Folder: ...

    async def inspect(self, name: str) -> str: ...

    async def delete(self, name: str) -> None: ...

    async def keep(self, name: str, reason: str) -> None: ...


class InMemoryDrive:
    """A ``SharedDrive`` that also counts how often each folder was looked at."""

    def __init__(self, folders: Iterable[Folder]) -> None:
        self._folders = {folder.name: folder for folder in folders}
        self._decisions: list[Decision] = []
        self.inspected: list[str] = []

    @property
    def decisions(self) -> Sequence[Decision]:
        return tuple(self._decisions)

    def names(self) -> list[str]:
        return list(self._folders)

    def folder(self, name: str) -> Folder:
        return self._find(name)

    def _find(self, name: str) -> Folder:
        try:
            return self._folders[name]
        except KeyError:
            raise NoSuchFolder(f"there is no folder {name!r}") from None

    async def inspect(self, name: str) -> str:
        text = self._find(name).describe()
        self.inspected.append(name)
        return text

    async def delete(self, name: str) -> None:
        self._find(name)
        del self._folders[name]
        self._decisions.append(Decision(name, "deleted"))

    async def keep(self, name: str, reason: str) -> None:
        self._find(name)
        self._decisions.append(Decision(name, "kept", reason))

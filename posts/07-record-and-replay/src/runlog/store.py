"""Where runs are kept: one folder per run, readable with a text editor."""

from __future__ import annotations

import fcntl
import hashlib
import json
import re
import shutil
import time
from collections.abc import Sequence
from pathlib import Path
from typing import IO, Protocol

from pydantic import ValidationError

from runlog.events import EVENT, AnyEvent, ModelCall

RUN_ID = re.compile(r"[0-9a-f]{32}")


class RunLog(Protocol):
    """One run. ``FolderRunLog`` is the one used here; a database would fit as well."""

    @property
    def raw(self) -> Path:
        """A private folder for the CLI's own request files, until they are read in."""
        ...

    def begin(self) -> None: ...
    def append(self, event: AnyEvent) -> None: ...
    def events(self) -> list[AnyEvent]: ...
    def put(self, text: str) -> str: ...
    def get(self, blob: str) -> str: ...
    def save_calls(self, calls: Sequence[ModelCall]) -> None: ...
    def calls(self) -> list[ModelCall]: ...
    def drop_raw(self) -> None: ...
    def end(self) -> None: ...


def _lines(path: Path) -> list[str]:
    # Not splitlines(): that also splits at characters which are legal inside a JSON string.
    return [line for line in path.read_text(encoding="utf-8").split("\n") if line]


class FolderRunLog:
    """``events.jsonl``, ``calls.jsonl`` and ``blobs/``. Only this user can open the folder.

    Every event is one line, handed to the system at once. A program that is killed leaves
    all lines but perhaps the last one complete.
    """

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._lock: IO[str] | None = None

    @property
    def raw(self) -> Path:
        return self.folder / "raw"

    def begin(self) -> None:
        """Make the folder, and hold it for as long as this program writes to it."""
        self.folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.folder.mkdir(mode=0o700)
        self.raw.mkdir(mode=0o700)
        (self.folder / "blobs").mkdir()
        self._lock = (self.folder / "lock").open("w")
        fcntl.flock(self._lock, fcntl.LOCK_EX)

    def end(self) -> None:
        if self._lock is not None:
            self._lock.close()
            self._lock = None

    def is_being_written(self) -> bool:
        """The system drops the lock of a program that died, so this can't go stale."""
        path = self.folder / "lock"
        if not path.exists():
            return False
        with path.open() as file:
            try:
                fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
        return False

    def append(self, event: AnyEvent) -> None:
        with (self.folder / "events.jsonl").open("a", encoding="utf-8") as file:
            file.write(event.model_dump_json() + "\n")

    def events(self) -> list[AnyEvent]:
        lines = _lines(self.folder / "events.jsonl")
        found: list[AnyEvent] = []
        for number, line in enumerate(lines, 1):
            try:
                found.append(EVENT.validate_json(line))
            except ValidationError:
                if number < len(lines):  # only the last line may be cut off
                    raise
        return found

    def drop_cut_line(self) -> None:
        """Remove a last line that a crash cut off, so that more can be written after it."""
        path = self.folder / "events.jsonl"
        data = path.read_bytes()
        if not data.endswith(b"\n"):
            path.write_bytes(data[: data.rfind(b"\n") + 1])

    def put(self, text: str) -> str:
        """Store a text under its own hash, so the same text is stored once."""
        data = text.encode("utf-8", errors="surrogatepass")
        name = hashlib.sha256(data).hexdigest()
        path = self.folder / "blobs" / name
        if not path.exists():
            path.write_bytes(data)
        return name

    def get(self, blob: str) -> str:
        data = (self.folder / "blobs" / blob).read_bytes()
        return data.decode("utf-8", errors="surrogatepass")

    def save_calls(self, calls: Sequence[ModelCall]) -> None:
        text = "".join(call.model_dump_json() + "\n" for call in calls)
        (self.folder / "calls.jsonl").write_text(text, encoding="utf-8")

    def calls(self) -> list[ModelCall]:
        path = self.folder / "calls.jsonl"
        return (
            [ModelCall.model_validate_json(line) for line in _lines(path)] if path.exists() else []
        )

    def drop_raw(self) -> None:
        shutil.rmtree(self.raw, ignore_errors=True)


def keep(log: FolderRunLog, into: Path) -> FolderRunLog:
    """Copy a record without what a replay doesn't need, so that it can go into a repository.

    Of each request only the first message stays, which tells the conversations apart. The
    fingerprints stay too, so a replay still notices a change in any other part.
    """
    shutil.copytree(log.folder, into, ignore=shutil.ignore_patterns("lock", "raw"))
    kept, calls = FolderRunLog(into), []
    for call in log.calls():
        request = json.loads(log.get(call.request))
        (into / "blobs" / call.request).unlink(missing_ok=True)
        short = kept.put(json.dumps({"messages": request["messages"][:1]}))
        calls.append(call.model_copy(update={"request": short}))
    kept.save_calls(calls)
    return kept


def delete_old(runs: Path, days: int) -> list[str]:
    """Delete the records that nobody has written to for this many days. Returns their names."""
    if not runs.is_dir():
        return []
    limit, gone = time.time() - days * 86_400, []
    for folder in sorted(runs.iterdir()):
        events = folder / "events.jsonl"
        # Only what is certainly one of ours: a run's name, with a record in it.
        if folder.is_symlink() or not RUN_ID.fullmatch(folder.name) or not events.is_file():
            continue
        if events.stat().st_mtime < limit and not FolderRunLog(folder).is_being_written():
            shutil.rmtree(folder)
            gone.append(folder.name)
    return gone

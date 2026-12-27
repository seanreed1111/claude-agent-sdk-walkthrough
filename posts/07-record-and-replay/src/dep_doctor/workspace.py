"""The agent works on a copy. The project itself changes only when the result is accepted."""

from __future__ import annotations

import difflib
import fnmatch
import hashlib
import shutil
from pathlib import Path

NOT_COPIED = (".env", ".env.*", "*.env", ".git", ".venv", "__pycache__", ".*_cache")


class ProjectChanged(Exception):
    """Somebody edited the project while the agent worked on its copy."""


def _is_left_out(path: Path) -> bool:
    # Links are left out too: one could point at a secret, or out of the project.
    name = path.name.casefold()
    return path.is_symlink() or any(fnmatch.fnmatch(name, p) for p in NOT_COPIED)


def _files(root: Path) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    for path in sorted(root.iterdir()):
        if _is_left_out(path):
            continue
        if path.is_dir():
            found |= {f"{path.name}/{name}": data for name, data in _files(path).items()}
        elif path.is_file():
            found[path.name] = path.read_bytes()
    return found


def _left_out(root: Path) -> list[str]:
    """What a person may miss in the copy: links and files named like secrets, not caches."""
    found: list[str] = []
    for path in sorted(root.iterdir()):
        if _is_left_out(path):
            if path.is_symlink() or path.is_file():
                found.append(path.name)
        elif path.is_dir():
            found += [f"{path.name}/{name}" for name in _left_out(path)]
    return found


def fingerprint(root: Path) -> str:
    """A short name for exactly these files. Any edit gives a new one, and undoing it the old."""
    digest = hashlib.sha256()
    for name, data in _files(root).items():
        digest.update(f"{name}\0{len(data)}\0".encode() + data)
    return digest.hexdigest()[:12]


class Workspace:
    """A copy of the project without its secrets, and what changed in it."""

    def __init__(self, project_dir: Path, folder: Path) -> None:
        self.project_dir = project_dir.resolve()
        self.start = _files(self.project_dir)
        self.left_out = _left_out(self.project_dir)
        self.root = (folder / self.project_dir.name).resolve()
        for name, data in self.start.items():
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            shutil.copymode(self.project_dir / name, target)

    def files(self) -> dict[str, bytes]:
        return _files(self.root)

    def name_of(self, path: str) -> str | None:
        """The file's name inside the workspace, or ``None`` if it isn't one of its files."""
        if "\0" in path:
            return None
        resolved = (self.root / path).resolve()
        if not resolved.is_relative_to(self.root):
            return None
        name = resolved.relative_to(self.root).as_posix()
        return name if name in self.files() else None

    def state(self) -> str:
        return fingerprint(self.root)

    def changed(self) -> dict[str, tuple[bytes, bytes]]:
        """Each file that differs from the start: its bytes before and now."""
        now = self.files()
        return {
            name: (self.start.get(name, b""), now.get(name, b""))
            for name in sorted(self.start.keys() | now.keys())
            if self.start.get(name) != now.get(name)
        }

    def diff(self) -> str:
        lines: list[str] = []
        for name, (before, after) in self.changed().items():
            old, new = (b.decode(errors="replace").splitlines() for b in (before, after))
            lines += difflib.unified_diff(old, new, f"before/{name}", f"after/{name}", lineterm="")
        return "\n".join(lines)

    def deliver(self) -> None:
        """Write the changed files back, unless the project moved on in the meantime."""
        if _files(self.project_dir) != self.start:
            raise ProjectChanged("the project changed while the agent was working")
        now = self.files()
        for name in self.changed():
            (self.project_dir / name).write_bytes(now[name])

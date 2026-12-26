"""Who may use which tool. One rule for the whole team, applied by a ``PreToolUse`` hook.

Hooks fire for a subagent's calls too, and the input then carries ``agent_type``. The
supervisor's own calls carry none.
"""

from __future__ import annotations

import fnmatch
from pathlib import Path, PurePosixPath
from typing import Any

SECRET_PATTERNS = (".env", ".env.*", "*.env")


def path_problem(project_dir: Path, candidate: str) -> str | None:
    """Why this path must not be read, or ``None``."""
    if "\0" in candidate:
        return "that is not a file name"
    root = project_dir.resolve()
    path = Path(candidate)
    resolved = (path if path.is_absolute() else root / path).resolve()
    if resolved != root and not resolved.is_relative_to(root):
        return f"{candidate} is outside the project"
    if any(
        fnmatch.fnmatch(name, p) for name in (path.name, resolved.name) for p in SECRET_PATTERNS
    ):
        return f"{path.name} may hold secrets and is never read"
    return None


def tool_problem(
    project_dir: Path, allowed: tuple[str, ...], tool_name: str, tool_input: dict[str, Any]
) -> str | None:
    """Why this agent must not make this call, or ``None``."""
    if tool_name not in allowed:
        return f"{tool_name} is not one of your tools"
    if tool_name == "Read":
        return path_problem(project_dir, str(tool_input.get("file_path", "")))
    if tool_name == "Glob":
        pattern = str(tool_input.get("pattern", ""))
        if pattern.startswith(("/", "~")) or ".." in PurePosixPath(pattern).parts:
            return f"glob pattern {pattern!r} reaches outside the project"
        return path_problem(project_dir, str(tool_input.get("path") or project_dir))
    return None

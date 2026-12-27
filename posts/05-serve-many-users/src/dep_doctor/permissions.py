"""What the agent may touch: this user's project, and nothing else on the server.

One ``PreToolUse`` hook decides for every tool. There is no ``can_use_tool`` callback:
nothing here needs approval, so the CLI refuses whatever the hook has no opinion on.
"""

from __future__ import annotations

import fnmatch
from pathlib import Path, PurePosixPath
from typing import Any

from claude_agent_sdk import HookContext, HookInput, HookJSONOutput, HookMatcher

from dep_doctor.tools import OSV_TOOL, PYPI_TOOL

FILE_TOOLS = ("Read", "Glob")
LOOKUP_TOOLS = (PYPI_TOOL, OSV_TOOL)
# ToolSearch loads the definitions of MCP tools. It reads no files.
ALLOWED_TOOLS = (*FILE_TOOLS, *LOOKUP_TOOLS, "ToolSearch")
SECRET_PATTERNS = (".env", ".env.*", "*.env")


def _path_problem(project_dir: Path, candidate: str) -> str | None:
    # For Glob, Claude Code expands "~" and trims spaces after this check has seen the raw
    # text. So "~" would look like a folder in the project and then list the server's home.
    # JavaScript also trims \ufeff, which Python's strip() leaves alone.
    is_trimmed = candidate == candidate.strip().strip("\ufeff")
    if not is_trimmed or candidate.startswith("~") or "\0" in candidate:
        return f"{candidate!r} is not a plain path"
    root = project_dir.resolve()
    path = Path(candidate)
    resolved = (path if path.is_absolute() else root / path).resolve()  # follows links
    if not resolved.is_relative_to(root):
        return f"{candidate} is outside the project"
    if any(fnmatch.fnmatch(n, p) for n in (path.name, resolved.name) for p in SECRET_PATTERNS):
        return f"{path.name} may hold secrets and is never read"
    return None


def tool_problem(project_dir: Path, tool_name: str, tool_input: dict[str, Any]) -> str | None:
    """Why the agent must not make this call, or ``None``."""
    if tool_name not in ALLOWED_TOOLS:
        return f"{tool_name} is not one of your tools"
    if tool_name == "Read":
        file_path = str(tool_input.get("file_path", ""))
        return _path_problem(project_dir, file_path) if file_path else "Read needs a file_path"
    if tool_name == "Glob":
        pattern = str(tool_input.get("pattern", ""))
        if pattern.strip().startswith(("/", "~")) or ".." in PurePosixPath(pattern).parts:
            return f"glob pattern {pattern!r} reaches outside the project"
        return _path_problem(project_dir, str(tool_input.get("path") or project_dir))
    return None


def make_guard(project_dir: Path) -> HookMatcher:
    """A ``PreToolUse`` hook for every tool, bound to one user's project."""

    async def guard(
        input_data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        if input_data["hook_event_name"] != "PreToolUse":
            return {}
        problem = tool_problem(project_dir, input_data["tool_name"], input_data["tool_input"])
        if problem is None:
            return {}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": problem,
            }
        }

    # on_failure="block": if the hook itself crashes, the tool call is blocked.
    return HookMatcher(hooks=[guard], on_failure="block")

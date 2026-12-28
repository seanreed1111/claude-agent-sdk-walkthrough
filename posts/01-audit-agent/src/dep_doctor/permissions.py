"""Permission checks for the agent's built-in tools.

One pure function, ``path_policy``, decides. Two SDK mechanisms call it:

- a ``PreToolUse`` hook, which runs before *every* tool call, so it can stop a Read
  of ``.env`` inside the project (reads inside ``cwd`` are otherwise auto-approved);
- a ``can_use_tool`` callback, which the SDK only calls for calls that still need
  approval after hooks, rules and the permission mode, such as reads outside ``cwd``.
"""

from __future__ import annotations

import fnmatch
from pathlib import Path, PurePosixPath
from typing import Any

from claude_agent_sdk import (
    CanUseTool,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

ALLOWED_TOOLS = ("Read", "Glob")
# Tools the agent loop itself uses, not steps of the audit. ToolSearch loads deferred
# MCP tool definitions; StructuredOutput hands back the final report. Neither reads
# files, so the callback lets them through.
INTERNAL_TOOLS = ("ToolSearch", "StructuredOutput")
SECRET_PATTERNS = (".env", ".env.*", "*.env")


def _resolve(project_dir: Path, candidate: str) -> Path:
    """Where a path really leads, with ``..`` and symlinks followed."""
    return (project_dir.resolve() / candidate).resolve()


def _is_secret(project_dir: Path, candidate: str) -> bool:
    # A symlink can have a harmless name, so the name of the file it leads to counts too.
    names = (Path(candidate).name, _resolve(project_dir, candidate).name)
    return any(fnmatch.fnmatch(name, pattern) for name in names for pattern in SECRET_PATTERNS)


def _inside(project_dir: Path, candidate: str) -> bool:
    # For Glob, the CLI trims the path and expands "~" after this check has seen the raw text.
    # So "~" would look like a folder in the project, and the CLI would list the home folder.
    # It also trims \ufeff, which Python's strip() leaves alone.
    if candidate.startswith("~") or candidate != candidate.strip().strip("\ufeff"):
        return False
    return _resolve(project_dir, candidate).is_relative_to(project_dir.resolve())


def path_policy(project_dir: Path, tool_name: str, tool_input: dict[str, Any]) -> str | None:
    """Return a reason to deny this tool call, or ``None`` to let it through."""
    if tool_name in INTERNAL_TOOLS:
        return None
    if tool_name not in ALLOWED_TOOLS:
        return f"{tool_name} is not available to this agent"

    if tool_name == "Read":
        file_path = str(tool_input.get("file_path", ""))
        if not file_path:
            return "Read needs a file_path"
        if not _inside(project_dir, file_path):
            return f"{file_path} is outside the project"
        if _is_secret(project_dir, file_path):
            return f"{Path(file_path).name} may hold secrets and is never read"
        return None

    # Glob: an optional search root plus a pattern relative to it.
    search_root = str(tool_input.get("path") or project_dir)
    if not _inside(project_dir, search_root):
        return f"{search_root} is outside the project"
    pattern = str(tool_input.get("pattern", ""))
    parts = PurePosixPath(pattern).parts
    if pattern.startswith(("/", "~")) or ".." in parts:
        return f"glob pattern {pattern!r} reaches outside the project"
    return None


def make_secret_file_hook(project_dir: Path) -> HookMatcher:
    """A ``PreToolUse`` hook for Read and Glob that applies ``path_policy``."""

    async def deny_secret_files(
        input_data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        if input_data["hook_event_name"] != "PreToolUse":
            return {}
        reason = path_policy(project_dir, input_data["tool_name"], input_data["tool_input"])
        if reason is None:
            return {}  # no opinion: the normal permission flow continues
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }

    # on_failure="block": if the hook itself crashes, the tool call is blocked.
    return HookMatcher(matcher="Read|Glob", hooks=[deny_secret_files], on_failure="block")


def make_can_use_tool(project_dir: Path) -> CanUseTool:
    """A ``can_use_tool`` callback that applies the same ``path_policy``."""

    async def can_use_tool(
        tool_name: str, tool_input: dict[str, Any], context: ToolPermissionContext
    ) -> PermissionResultAllow | PermissionResultDeny:
        reason = path_policy(project_dir, tool_name, tool_input)
        if reason is None:
            return PermissionResultAllow()
        return PermissionResultDeny(message=reason)

    return can_use_tool

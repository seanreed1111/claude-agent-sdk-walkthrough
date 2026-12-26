"""The colleague's hook. The function is right; what matters is how a script registers it."""

from __future__ import annotations

from pathlib import Path

from claude_agent_sdk import HookContext, HookInput, HookJSONOutput


async def block_secrets(
    input_data: HookInput, tool_use_id: str | None, context: HookContext
) -> HookJSONOutput:
    """Refuse any tool call whose file_path is a .env file."""
    if input_data["hook_event_name"] != "PreToolUse":
        return {}
    path = Path(str(input_data["tool_input"].get("file_path", "")))
    if not path.name.startswith(".env"):
        return {}
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"{path.name} may hold secrets",
        }
    }

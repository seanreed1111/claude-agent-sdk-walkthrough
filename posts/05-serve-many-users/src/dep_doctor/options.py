"""Builds the ``ClaudeAgentOptions`` for one message. Nothing here outlives that message."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from claude_agent_sdk import ClaudeAgentOptions, McpSdkServerConfig, SessionStore
from pydantic import SecretStr

from dep_doctor.config import Settings
from dep_doctor.permissions import FILE_TOOLS, LOOKUP_TOOLS, make_guard
from dep_doctor.prompts import SYSTEM_PROMPT
from dep_doctor.tools import SERVER_KEY


def build_options(
    settings: Settings,
    key: SecretStr,
    project_dir: Path,
    config_dir: Path,
    lookups: McpSdkServerConfig,
    store: SessionStore,
    conversation_id: UUID,
    *,
    is_follow_up: bool,
) -> ClaudeAgentOptions:
    session = str(conversation_id)
    return ClaudeAgentOptions(
        # The conversation: our id is also the SDK's session id.
        resume=session if is_follow_up else None,
        session_id=None if is_follow_up else session,
        session_store=store,
        # snapshot=False: old conversations get today's instructions, not the ones they
        # started with.
        system_prompt={"type": "custom", "prompt": SYSTEM_PROMPT, "snapshot": False},
        model=settings.model,
        # Both limits count this message only, not the whole conversation.
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        # What it may touch.
        cwd=project_dir,
        tools=list(FILE_TOOLS),
        allowed_tools=list(LOOKUP_TOOLS),
        mcp_servers={SERVER_KEY: lookups},
        hooks={"PreToolUse": [make_guard(project_dir)]},
        permission_mode="default",
        # Without this, "@/home/bob/notes.txt" in a message is replaced by that file, and
        # "/clear" is a command.
        verbatim_prompts=True,
        include_partial_messages=True,  # text as it is written
        # The SDK's default is 1 MiB for one message from the CLI. Reading a few ordinary
        # files side by side is more than that, and then the run crashes.
        max_buffer_size=32 * 1024 * 1024,
        # Nothing from the machine this runs on.
        setting_sources=[],
        strict_mcp_config=True,
        env={
            "ANTHROPIC_API_KEY": key.get_secret_value(),
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
            # Empty and new for every message. When the store has no transcript, the SDK
            # looks for one in this folder, and must not find another user's.
            "CLAUDE_CONFIG_DIR": str(config_dir),
        },
    )

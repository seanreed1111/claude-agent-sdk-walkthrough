"""DELIBERATELY WRONG. The practice script at the end of post 3. Never copy from it.

Like ``flawed.py``, it only runs inside a ``Lab``.
"""

from __future__ import annotations

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage

from read_a_run.lab import query  # the lab's query(), NOT claude_agent_sdk.query


async def release_notes(repo: str, commits: str) -> str:
    options = ClaudeAgentOptions(
        cwd=repo,
        tools=("Read",),
        permission_mode="acceptEdits",
        setting_sources=["project"],
        model="sonnet",
        max_turns=10,
    )
    notes = ""
    async for message in query(
        prompt=f"Write release notes for these commits:\n{commits}",
        options=options,
    ):
        if isinstance(message, ResultMessage):
            notes = message.result
    return notes

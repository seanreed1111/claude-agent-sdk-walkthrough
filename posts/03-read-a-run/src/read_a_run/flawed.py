"""DELIBERATELY WRONG. This is the script under review in post 3. Never copy from it.

It can't touch real files or use a real key. The ``query`` it imports is the lab's, which
refuses to run outside a lab's temporary folder. ``repaired.py`` is the version to copy.
"""

from __future__ import annotations

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage

from read_a_run.guard import block_secrets
from read_a_run.lab import query  # the lab's query(), NOT claude_agent_sdk.query
from read_a_run.models import REPORT_SCHEMA


async def nightly_audit(repo: str, ticket: str) -> dict | None:
    options = ClaudeAgentOptions(
        cwd=repo,
        allowed_tools=["Read", "Glob"],
        disallowed_tools="Bash",
        hooks={"PreToolUse": [{"matcher": "Read", "hooks": [block_secrets]}]},
        output_format=REPORT_SCHEMA,
        max_turns=0,
    )
    async for message in query(
        prompt=f"Audit this repo, then write report.md. Ticket: {ticket}",
        options=options,
    ):
        if isinstance(message, ResultMessage):
            print(f"Done: {message.subtype}")
            return message.structured_output
    return None

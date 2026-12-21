"""Runs one audit through the agent loop."""

from __future__ import annotations

from typing import TextIO

from claude_agent_sdk import ClaudeAgentOptions, ResultError, ResultMessage

from dep_doctor.render import render_message
from dep_doctor.runner import AgentRunner


class AuditFailed(Exception):
    """The agent loop ended with an error result (budget, turns, API error...)."""

    def __init__(self, subtype: str | None, errors: list[str] | None = None) -> None:
        self.subtype = subtype
        self.errors = errors or []
        detail = "; ".join(self.errors)
        super().__init__(f"audit failed: {subtype}" + (f" ({detail})" if detail else ""))


async def audit_once(
    runner: AgentRunner, options: ClaudeAgentOptions, prompt: str, out: TextIO
) -> ResultMessage:
    """Stream every message to ``out`` and return the final ``ResultMessage``."""
    result: ResultMessage | None = None
    try:
        async for message in runner.run(prompt, options):
            render_message(message, out)
            if isinstance(message, ResultMessage):
                result = message
    except ResultError as exc:
        # query() yields the error ResultMessage, then raises ResultError.
        raise AuditFailed(exc.subtype, exc.errors) from exc
    if result is None:
        raise AuditFailed("no_result")
    if result.is_error:
        raise AuditFailed(result.subtype, result.errors)
    return result

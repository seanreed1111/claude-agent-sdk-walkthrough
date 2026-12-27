"""Steps 1 and 2 of the post, with their flaws. WRONG ON PURPOSE: don't build on this.

- ``/ask`` starts from nothing every time.
- ``/chat`` remembers, but "the latest conversation in this folder" is the latest one of
  anybody who used it.
"""

from __future__ import annotations

import dataclasses

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query
from fastapi import FastAPI, HTTPException

from dep_doctor.models import Answered, Question


async def _run(text: str, options: ClaudeAgentOptions) -> Answered:
    async for message in query(prompt=text, options=options):
        if isinstance(message, ResultMessage) and not message.is_error:
            return Answered(
                text=message.result or "", cost_usd=message.total_cost_usd or 0.0, is_saved=True
            )
    raise HTTPException(502, "no answer")


def create_starting_point(options: ClaudeAgentOptions) -> FastAPI:
    """``options`` must set ``CLAUDE_CONFIG_DIR``, or ``/chat`` continues your own sessions."""
    if "CLAUDE_CONFIG_DIR" not in options.env:
        raise ValueError("give the starting point a CLAUDE_CONFIG_DIR of its own")
    app = FastAPI(title="dep-doctor, the starting point")

    @app.post("/ask")
    async def ask(question: Question) -> Answered:
        return await _run(question.text, options)

    @app.post("/chat")
    async def chat(question: Question) -> Answered:
        return await _run(question.text, dataclasses.replace(options, continue_conversation=True))

    return app

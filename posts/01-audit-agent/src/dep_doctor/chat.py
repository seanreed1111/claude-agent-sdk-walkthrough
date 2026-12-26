"""A multi-turn conversation with ``ClaudeSDKClient``.

``query()`` is one prompt, one answer. ``ClaudeSDKClient`` keeps the session open,
so a follow-up question sees the whole audit that came before it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Protocol, TextIO

from claude_agent_sdk import Message, ResultError, ResultMessage

from dep_doctor.agent import AuditFailed
from dep_doctor.render import render_message


class ChatClient(Protocol):
    """The two ``ClaudeSDKClient`` methods this module uses."""

    async def query(self, prompt: str) -> None: ...

    def receive_response(self) -> AsyncIterator[Message]: ...


async def _one_turn(client: ChatClient, prompt: str, out: TextIO) -> ResultMessage:
    await client.query(prompt)
    result: ResultMessage | None = None
    try:
        async for message in client.receive_response():  # stops after the ResultMessage
            render_message(message, out)
            if isinstance(message, ResultMessage):
                result = message
    except ResultError as exc:
        raise AuditFailed(exc.subtype, exc.errors) from exc
    if result is None:
        raise AuditFailed("no_result")
    if result.is_error:
        raise AuditFailed(result.subtype, result.errors)
    return result


async def chat(
    client: ChatClient, first_prompt: str, follow_ups: Sequence[str], out: TextIO
) -> list[ResultMessage]:
    """Send the audit, then each follow-up, all in the same session."""
    results = [await _one_turn(client, first_prompt, out)]
    for question in follow_ups:
        print(f"\n> {question}", file=out)
        results.append(await _one_turn(client, question, out))
    return results

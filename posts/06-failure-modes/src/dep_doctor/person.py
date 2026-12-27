"""The person who asked for the work, for the decisions that are theirs."""

from __future__ import annotations

from typing import Protocol

import anyio


class Person(Protocol):
    async def decide(self, question: str, reason: str) -> bool | None:
        """Yes, no, or ``None`` when nobody is there to answer."""
        ...


class Nobody:
    """For runs without a person, such as a nightly job. Nothing is ever assumed."""

    async def decide(self, question: str, reason: str) -> bool | None:
        return None


class TerminalPerson:
    """Asks in the terminal. The question is the program's, and the reason is the agent's.

    Anything but a clear yes or no counts as no answer.
    """

    async def decide(self, question: str, reason: str) -> bool | None:
        prompt = f"\n{question}\n  The agent's reason: {reason}\n  [y/n] "
        try:
            answer = await anyio.to_thread.run_sync(input, prompt, abandon_on_cancel=True)
        except EOFError:  # Ctrl-D
            return None
        return {"y": True, "yes": True, "n": False, "no": False}.get(answer.strip().lower())

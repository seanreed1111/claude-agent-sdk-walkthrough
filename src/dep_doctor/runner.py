"""The seam between our code and the SDK's agent loop.

Everything that runs the agent talks to an ``AgentRunner``. ``SdkRunner`` is the real
one; tests use a fake that yields scripted messages, so no API key is needed.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from claude_agent_sdk import ClaudeAgentOptions, Message, query


class AgentRunner(Protocol):
    """Runs one prompt through the agent loop and streams back every message."""

    def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]: ...


class SdkRunner:
    """``AgentRunner`` backed by ``claude_agent_sdk.query()``."""

    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        async for message in query(prompt=prompt, options=options):
            yield message

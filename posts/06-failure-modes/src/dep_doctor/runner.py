"""The seam between our code and the SDK's agent loop.

Everything that runs an agent talks to an ``AgentRunner``. ``SdkRunner`` is the real one;
tests point the same CLI at a scripted model, or use a fake that starts nothing.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, Message


class AgentRunner(Protocol):
    """Runs one prompt through the agent loop. The last message is the ``ResultMessage``."""

    def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]: ...


class SdkRunner:
    """``AgentRunner`` that hands over the result and then closes the run.

    ``query()`` would read on after the result, which is a trap here. When a budget runs out
    inside a subagent, the result says so. But with hooks or an in-process MCP server in
    place, the subagent keeps going, and spending, until somebody closes the run.
    ``receive_response()`` ends at the first result, and leaving the ``async with`` stops
    the process.

    That is safe only because nothing works in the background: see ``build_options()``.
    """

    async def run(self, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        async with ClaudeSDKClient(options) as client:
            await client.query(prompt)
            async for message in client.receive_response():
                yield message

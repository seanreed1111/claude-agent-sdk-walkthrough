"""The seam between the audit and the SDK. Pass the lab's query, or the SDK's own."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from claude_agent_sdk import ClaudeAgentOptions, Message


class RunQuery(Protocol):
    """The part of ``claude_agent_sdk.query`` that the audit uses."""

    def __call__(self, *, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]: ...

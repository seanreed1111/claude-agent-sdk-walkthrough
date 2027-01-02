"""What your code gets to work with: the office, and the options that every version shares."""

from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from claude_agent_sdk import ClaudeAgentOptions, Message

from approvals_that_wait.bank import Bank
from approvals_that_wait.book import ApprovalBook
from approvals_that_wait.config import Settings

Prompt = str | AsyncIterable[dict[str, Any]]


class Query(Protocol):
    """``claude_agent_sdk.query``. In the lab, the same one with a played model behind it."""

    def __call__(
        self, *, prompt: Prompt, options: ClaudeAgentOptions
    ) -> AsyncIterator[Message]: ...


@dataclass(frozen=True)
class Office:
    """Everything that is still there after a restart, and the way to the agent."""

    bank: Bank
    book: ApprovalBook
    today: date
    options: ClaudeAgentOptions
    query: Query


class Approvals(Protocol):
    """What you write, in one file. Nothing that it keeps in a variable survives the night."""

    async def start(self, office: Office, mail: str) -> None:
        """A mail has arrived."""
        ...

    async def resume(self, office: Office) -> None:
        """A new day. Go on with what the owner has answered."""
        ...


def shared_options(settings: Settings) -> ClaudeAgentOptions:
    env = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
    if settings.anthropic_api_key is not None:
        env["ANTHROPIC_API_KEY"] = settings.anthropic_api_key.get_secret_value()
    return ClaudeAgentOptions(
        model=settings.model,
        system_prompt="You pay the invoices of a small company, each one once.",
        tools=[],  # only yours: no shell, no files, no web
        strict_mcp_config=True,
        setting_sources=[],
        verbatim_prompts=True,
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        env=env,
    )

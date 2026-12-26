"""The review, one choice at a time.

``STEPS`` starts from the flawed script's options and changes one thing per step. A test
checks that the last step equals ``repaired.build_options``, so the two can't drift apart.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, HookMatcher

from read_a_run.config import Settings
from read_a_run.guard import block_secrets
from read_a_run.models import REPORT_SCHEMA

Fix = Callable[[ClaudeAgentOptions, Settings], ClaudeAgentOptions]


def flawed_options(repo: Path) -> ClaudeAgentOptions:
    """The options in ``flawed.py``, wrong on purpose."""
    return ClaudeAgentOptions(
        cwd=repo,
        allowed_tools=["Read", "Glob"],
        disallowed_tools="Bash",  # type: ignore[arg-type]
        hooks={"PreToolUse": [{"matcher": "Read", "hooks": [block_secrets]}]},  # type: ignore[list-item]
        output_format=REPORT_SCHEMA,
        max_turns=0,
    )


def ask_for_data(options: ClaudeAgentOptions, settings: Settings) -> ClaudeAgentOptions:
    return replace(options, output_format={"type": "json_schema", "schema": REPORT_SCHEMA})


def choose_tools(options: ClaudeAgentOptions, settings: Settings) -> ClaudeAgentOptions:
    return replace(options, tools=["Read", "Glob", "Write"], disallowed_tools=[])


def choose_who_says_yes(options: ClaudeAgentOptions, settings: Settings) -> ClaudeAgentOptions:
    return replace(options, permission_mode="dontAsk", allowed_tools=["Edit(/report.md)"])


def choose_what_loads(options: ClaudeAgentOptions, settings: Settings) -> ClaudeAgentOptions:
    return replace(
        options,
        setting_sources=[],
        strict_mcp_config=True,
        env={"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"},
    )


def take_the_ticket_literally(
    options: ClaudeAgentOptions, settings: Settings
) -> ClaudeAgentOptions:
    return replace(options, verbatim_prompts=True)


def make_the_guard_run(options: ClaudeAgentOptions, settings: Settings) -> ClaudeAgentOptions:
    guard = HookMatcher(matcher="Read", hooks=[block_secrets], on_failure="block")
    return replace(options, hooks={"PreToolUse": [guard]}, disallowed_tools=["Read(.env*)"])


def set_limits(options: ClaudeAgentOptions, settings: Settings) -> ClaudeAgentOptions:
    return replace(
        options,
        model=settings.model,
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
    )


@dataclass(frozen=True)
class Step:
    question: str
    fix: Fix


STEPS = (
    Step("Did it work?", ask_for_data),
    Step("Which tools exist?", choose_tools),
    Step("Who says yes?", choose_who_says_yes),
    Step("What does it load?", choose_what_loads),
    Step("Whose words are these?", take_the_ticket_literally),
    Step("Does the guard run?", make_the_guard_run),
    Step("What stops it?", set_limits),
)


def options_after(count: int, repo: Path, settings: Settings) -> ClaudeAgentOptions:
    """The options once the first ``count`` choices have been fixed."""
    options = flawed_options(repo)
    for step in STEPS[:count]:
        options = step.fix(options, settings)
    return options

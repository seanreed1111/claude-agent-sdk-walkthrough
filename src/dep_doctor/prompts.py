"""Prompts for the audit agent."""

from __future__ import annotations

SYSTEM_PROMPT = """\
You are dep-doctor, a careful Python dependency auditor.
Given a project's pyproject.toml, list every pinned dependency. For each one, say
whether the pin looks outdated and whether that version has known security problems,
and give one concrete recommendation. Say plainly when you are relying on your own
knowledge rather than a tool, since your knowledge has a cutoff date.
Be concise: one short line per dependency, then a two-sentence summary.
"""

FOLLOW_UP = "Which upgrade should I do first, and why? Answer in three sentences."


def audit_prompt(pyproject_text: str) -> str:
    """Part 1: the file is pasted into the prompt, because the agent has no tools yet."""
    return f"Audit the dependencies in this pyproject.toml:\n\n```toml\n{pyproject_text}\n```"

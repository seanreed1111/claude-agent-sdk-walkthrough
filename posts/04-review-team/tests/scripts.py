"""Scripts for the specialists and the supervisor, shared by the integration tests."""

from __future__ import annotations

import json
from typing import Any

from tests.scripted_api import Block, call, say

BREAKING = {"name": "contextfilter", "in_version": "3.1.0", "instead": "pass_context"}
IMPORT_LINE = "from jinja2 import Environment, contextfilter"
USE = {"change": "contextfilter", "file": "order_emails.py", "line": 8, "code": IMPORT_LINE}
SECURITY = {
    "status": "done",
    "package": "jinja2",
    "severity": "medium",
    "advisories": [
        {
            "id": "CVE-2024-22195",
            "fixed_in": ["3.1.3"],
            "matters_when": "It passes user input as keys to the xmlattr filter.",
        }
    ],
}
CHANGES = {"status": "done", "package": "jinja2", "breaking": [BREAKING]}
USAGE = {
    "status": "done",
    "package": "jinja2",
    "files_read": ["order_emails.py"],
    "uses": [USE],
}
GOOD = {"security": SECURITY, "changes": CHANGES, "usage": USAGE}


def failed(kind: str) -> dict[str, Any]:
    return {"status": "failed", "kind": kind, "detail": "PyPI timed out.", "finished": []}


def hand_in(role: str, prompt: dict[str, Any], outcome: dict[str, Any]) -> Block:
    """A subagent files with its tool. A run of its own answers with structured output."""
    if "task_id" in prompt:
        return call(f"mcp__desk__file_{role}", task_id=prompt["task_id"], outcome=outcome)
    return call("StructuredOutput", outcome=outcome)


def look_up(role: str, prompt: dict[str, Any]) -> Block:
    """The look-up this role's task calls for."""
    task = prompt["task"]
    if role == "usage":
        return call("Read", file_path="order_emails.py")
    name = {"security": "advisories", "changes": "changelog"}[role]
    query = {key: task[key] for key in ("package", "pinned", "target")}
    return call(f"mcp__sources__{name}", **query)


def files(role: str, *outcomes: dict[str, Any]):
    """A specialist that looks things up, hands these in, one per turn, then stops."""

    def play(prompt: dict[str, Any], turn: int) -> list[Block]:
        if turn == 0:
            return [look_up(role, prompt)]
        if turn <= len(outcomes):
            return [hand_in(role, prompt, outcomes[turn - 1])]
        return [say("filed")]

    return play


def good_team(**changed: Any) -> dict[str, Any]:
    return {role: files(role, outcome) for role, outcome in GOOD.items()} | changed


def delegate(role: str, package: str = "jinja2", **extra: Any) -> Block:
    prompt = json.dumps({"package": package} | extra)
    return call("Agent", description=role, subagent_type=role, prompt=prompt)


def review(action: str, severity: str = "medium", package: str = "jinja2") -> Block:
    decision = {
        "package": package,
        "action": action,
        "severity": severity,
        "because": "One import has to change first.",
    }
    return call("StructuredOutput", decisions=[decision])

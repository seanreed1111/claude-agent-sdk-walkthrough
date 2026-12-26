"""All three pins of order-emails, with every specialist: the run shown in the post.

Run it with ``-s`` to see the output.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.fakes import Cast
from tests.integration.conftest import ReviewHarness
from tests.scripted_api import Block, call
from tests.scripts import BREAKING, USAGE, USE, delegate, hand_in, look_up

pytestmark = pytest.mark.anyio

SEVERITY = {"requests": "medium", "urllib3": "high", "jinja2": "medium"}
CHANGED = {
    "requests": [],
    "urllib3": [{"name": "method_whitelist", "in_version": "2.0.0", "instead": "allowed_methods"}],
    "jinja2": [BREAKING],
}
USED = {"urllib3": [], "jinja2": [USE]}
ACTIONS = {"requests": "upgrade", "urllib3": "upgrade", "jinja2": "change_code_first"}
BECAUSE = {
    "requests": "Nothing in its changelog breaks existing code.",
    "urllib3": "Its one breaking change isn't used here.",
    "jinja2": "contextfilter is gone, and one import still uses it.",
}


def security(prompt: dict[str, Any], turn: int) -> list[Block]:
    if turn == 0:
        return [look_up("security", prompt)]
    package = prompt["task"]["package"]
    advisory = {"id": "CVE-2024-1", "fixed_in": ["2.32.0"], "matters_when": "Scripted answer."}
    report = {
        "status": "done",
        "package": package,
        "severity": SEVERITY[package],
        "advisories": [advisory],
    }
    return [hand_in("security", prompt, report)]


def changes(prompt: dict[str, Any], turn: int) -> list[Block]:
    if turn == 0:
        return [look_up("changes", prompt)]
    package = prompt["task"]["package"]
    report = {"status": "done", "package": package, "breaking": CHANGED[package]}
    return [hand_in("changes", prompt, report)]


def usage(prompt: dict[str, Any], turn: int) -> list[Block]:
    if turn == 0:
        return [look_up("usage", prompt)]
    package = prompt["task"]["package"]
    uses = [use | {"line": 3} for use in USED[package]] if turn == 1 else USED[package]
    return [hand_in("usage", prompt, USAGE | {"package": package, "uses": uses})]


async def test_three_packages_and_up_to_three_specialists_each(harness: ReviewHarness) -> None:
    harness.only("requests", "urllib3", "jinja2")
    decisions = [
        {"package": p, "action": ACTIONS[p], "severity": SEVERITY[p], "because": BECAUSE[p]}
        for p in ACTIONS
    ]
    cast = Cast(
        [
            [delegate(role, package) for package in ACTIONS for role in ("security", "changes")],
            [delegate("usage", "urllib3"), delegate("usage", "jinja2")],
            [call("StructuredOutput", decisions=decisions)],
        ],
        security=security,
        changes=changes,
        usage=usage,
    )
    run = await harness.run("subagents", cast)
    print(run.output)
    assert run.code == 0
    assert run.output.count(": asked") == 8 and run.output.count(": done") == 8
    assert "usage(jinja2): sent back: order_emails.py line 3 does not read" in run.output
    assert "urllib3    1.26.18 -> 2.8.1: upgrade (severity high)" in run.output

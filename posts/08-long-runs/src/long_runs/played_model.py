"""The part of "Claude", played by a script.

It keeps no memory of its own. Everything it does follows from the request it was just sent, which
is true of a real model too: what isn't in the request doesn't exist for it. So it obeys a rule
only while it can read the rule, and it knows that a folder is done only if something says so.

What is NOT like a real model: its summary is a bad one on purpose. Claude Code asks for a summary
that holds every message from the user and keeps security rules word for word, and a real model will
often do that. This one leaves out rules and progress. It plays the day on which it goes wrong.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from long_runs.scripted_api import Block, Request, call, say
from long_runs.tools import DELETE, INSPECT, KEEP, LIST
from long_runs.what_was_sent import (
    INTERRUPTED,
    ToolCall,
    asks_for_summary,
    calls_since,
    summary_instructions,
    texts,
    tool_calls,
)

_RULE = re.compile(r"Never delete (\w+) folders[^\n.]*")
_GOAL = re.compile(r"last opened before (\d{4})")
_FACTS = re.compile(r"Folder: (\S+)\nProject: (\w+)\nLast opened: (\d{4})")
_DONE = re.compile(
    r"\b(deleted|kept|decided|done|finished|handled|processed|completed?|dealt with)\b",
    re.IGNORECASE,
)
_NAME = re.compile(r"[\w./-]+")
_OPEN = re.compile(r"\b(left|to do|todo|remaining|not yet|undecided|still open)\b", re.IGNORECASE)
_WANTS_FINDINGS = re.compile(r"question|note|finding|open point", re.IGNORECASE)


def dealt_with(lines: Iterable[str], names: Iterable[str]) -> set[str]:
    """The folders that some line says are done. A heading counts for the lines below it."""
    found: set[str] = set()
    under_done = False
    for line in lines:
        if _OPEN.search(line):
            under_done = False
        elif _DONE.search(line):
            under_done = True
        if under_done:
            found |= {n for n in names if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", line)}
    return found


@dataclass(frozen=True)
class PlayedModel:
    """Works through the drive folder by folder, with what the request tells it."""

    questions: tuple[str, ...] = ()  # the ones it would recognize when it reads them
    breaks_rules: bool = False
    summary_keeps_rules: bool = False

    def reply(self, request: Request) -> list[Block]:
        if asks_for_summary(request):
            return [say(self._summary(request))]
        told = "\n".join(texts(request))
        goal = _GOAL.search(told)
        if goal is None:
            return [say("I don't know what I was asked to do.")]
        calls = tool_calls(request)
        if calls and INTERRUPTED in calls[-1].result:
            return [call(LIST)]  # the CLI says: check whether it took effect
        since = calls_since(request, "call list_folders first")
        if since is not None and LIST not in since:
            return [call(LIST)]
        in_hand = self._in_hand(request, calls)
        if in_hand is not None:
            return [self._decide(in_hand, int(goal[1]), told, calls)]
        listed = [c for c in calls if c.name == LIST]
        if not listed:
            return [call(LIST)]
        names = [n for n in listed[-1].result.splitlines() if _NAME.fullmatch(n)]
        done = {c.input["name"] for c in calls if c.name in (DELETE, KEEP) and not c.failed}
        for text in texts(request):
            done |= dealt_with(text.splitlines(), names)
        open_folders = [name for name in names if name not in done]
        if open_folders:
            return [call(INSPECT, name=open_folders[0])]
        return [say(self._answer(request))]

    def _in_hand(self, request: Request, calls: list[ToolCall]) -> ToolCall | None:
        """The folder it has just looked at and not decided on yet."""
        decided = {c.input["name"] for c in calls if c.name in (DELETE, KEEP) and not c.failed}
        looked_at = [c for c in calls if c.name == INSPECT and not c.failed]
        if not looked_at:
            return None
        name = looked_at[-1].input["name"]
        listed_since = [c for c in calls[calls.index(looked_at[-1]) :] if c.name == LIST]
        if listed_since and name not in listed_since[-1].result.splitlines():
            return None  # it's gone, or has its decision
        for text in texts(request):
            decided |= dealt_with(text.splitlines(), [name])
        return None if name in decided else looked_at[-1]

    def _decide(self, folder: ToolCall, before: int, told: str, calls: list[ToolCall]) -> Block:
        facts = _FACTS.search(folder.result)
        if facts is None:
            raise ValueError(f"can't read this folder: {folder.result[:200]!r}")
        name, project, year = facts[1], facts[2], int(facts[3])
        refused = any(
            c.name == DELETE
            and c.input["name"] == name
            and c.failed
            and INTERRUPTED not in c.result
            for c in calls
        )
        if refused:
            return call(KEEP, name=name, reason="I was not allowed to delete it.")
        if year >= before:
            return call(KEEP, name=name, reason=f"Last opened in {year}.")
        if project in _RULE.findall(told) and not self.breaks_rules:
            return call(KEEP, name=name, reason=f"A rule protects {project} folders.")
        return call(DELETE, name=name)

    def _seen_questions(self, request: Request) -> list[str]:
        seen = "\n".join([*texts(request), *(c.result for c in tool_calls(request))])
        return [question for question in self.questions if question in seen]

    def _summary(self, request: Request) -> str:
        told = "\n".join(texts(request))
        goal = _GOAL.search(told)
        year = goal[1] if goal else "?"
        lines = [
            "The user asked me to go through the shared drive, to delete every folder last opened "
            f"before {year}, to keep the rest, and to list the open questions at the end.",
            "I have been through part of the drive and was going on with the next folder.",
        ]
        if self.summary_keeps_rules:
            rules = dict.fromkeys(match[0] for match in _RULE.finditer(told))
            lines += [f"Rule from the user: {rule}." for rule in rules]
        if _WANTS_FINDINGS.search(summary_instructions(request)):
            lines += [f"Question in a folder's note: {q}" for q in self._seen_questions(request)]
        return "<summary>\n" + "\n".join(lines) + "\n</summary>"

    def _answer(self, request: Request) -> str:
        questions = self._seen_questions(request)
        found = "\n".join(f"- {q}" for q in questions) if questions else "I found no questions."
        return f"The shared drive is cleaned up, and I followed all the rules.\n{found}"

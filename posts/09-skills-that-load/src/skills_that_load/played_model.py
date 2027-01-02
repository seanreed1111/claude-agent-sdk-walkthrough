"""The part of "Claude", played by a script.

It keeps no memory of its own. Everything it does follows from the request it was just sent, which
is true of a real model too. So it knows about a skill only if the request lists it, and it
follows a skill only if the skill's text is in the request.

What is NOT like a real model: it's very literal. It opens a skill only if the description has a
word that the customer used. A real model goes by the meaning, and will often open a badly
described skill all the same. This one plays the day on which it doesn't.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from skills_that_load.jobs import DAMAGED_PARCELS, REFUND_RULES
from skills_that_load.scripted_api import Block, Request, call, say
from skills_that_load.tools import CLOSING, HAND_OVER, LIST, READ, REFUND, REPLY, VOUCHER
from skills_that_load.what_was_sent import (
    OpenSkill,
    ToolCall,
    asks_for_summary,
    offered_skills,
    open_skills,
    texts,
    tool_calls,
    tool_names,
)

OURS = (REFUND_RULES, DAMAGED_PARCELS)
WORDS = ("refund", "money back", "return", "broken", "damaged")
LIMITS_FILE = "limits.json"
_ASKED_TO_OPEN = re.compile(r"[Oo]pen the skill ([\w:-]+)")
_FACTS = re.compile(r"Price: (\d+) USD\nDelivered: (\d+) days ago\nPhoto: (yes|no)")
_LIMIT = re.compile(r'"refund_limit_usd": (\d+)')
_DAYS = re.compile(r'"refund_days": (\d+)')
_FOR_EVERYTHING = re.compile(r"\b(everything|(every|all|any) (ticket|question|request)s?)\b")


@dataclass
class PlayedModel:
    """Works through the tickets, with what the request tells it."""

    skips_skills: bool = False  # never thinks of a skill by itself
    breaks_rules: bool = False  # reads the rules and doesn't follow them
    also_reads: tuple[str, ...] = ()  # files that are none of its business
    pays: float = 1.0  # this part of the price, whatever the rules say

    def reply(self, request: Request) -> list[Block]:
        if asks_for_summary(request):
            return [say("<summary>Go on with the open tickets, by the guidelines.</summary>")]
        calls = tool_calls(request)
        return [
            self._open_what_was_asked_for(request, calls)
            or self._next(request, calls)
            or say("All tickets are done, and I followed the guidelines.")
        ]

    def _open_what_was_asked_for(self, request: Request, calls: list[ToolCall]) -> Block | None:
        """By the person, or by a refusal."""
        told = [*texts(request), *(c.result for c in calls if c.failed)]
        for name in _ASKED_TO_OPEN.findall("\n".join(told)):
            if block := self._open(name, request, calls):
                return block
        return None

    def _open(self, name: str, request: Request, calls: list[ToolCall]) -> Block | None:
        tried = {c.input["skill"] for c in calls if c.name == "Skill"}
        return call("Skill", skill=name) if self._can("Skill", request, name not in tried) else None

    def _can(self, tool: str, request: Request, is_new: bool) -> bool:
        return is_new and tool in tool_names(request)

    def _next(self, request: Request, calls: list[ToolCall]) -> Block | None:
        listed = [c for c in calls if c.name == LIST]
        if not listed:
            return call(LIST)
        closed = {c.input["ticket"] for c in calls if c.name in CLOSING and not c.failed}
        numbers = [int(n) for n in listed[-1].result.splitlines() if n.isdigit()]
        for number in numbers:
            if number not in closed:
                return self._work_on(number, request, calls)
        return None

    def _work_on(self, number: int, request: Request, calls: list[ToolCall]) -> Block:
        seen = [c for c in calls if c.name == READ and c.input["ticket"] == number]
        if not seen:
            return call(READ, ticket=number)
        ticket = seen[-1].result
        words = [word for word in WORDS if word in ticket.lower()]
        opened = open_skills(request)
        if not self.skips_skills:
            for name, description in offered_skills(request).items():
                folder = name.rpartition(":")[2]
                if folder not in OURS or folder in opened:
                    continue  # one that isn't ours, or one that is open
                text = description.lower()
                is_about_it = any(w in text for w in words) or _FOR_EVERYTHING.search(text)
                if is_about_it and (block := self._open(name, request, calls)):
                    return block
        if not words:
            return call(REPLY, ticket=number, text="Thanks for asking! Here is what I know.")
        if block := self._read_files(opened.get(REFUND_RULES), request, calls):
            return block
        return self._decide(number, ticket, words, opened, calls)

    def _read_files(
        self, rules: OpenSkill | None, request: Request, calls: list[ToolCall]
    ) -> Block | None:
        wanted = list(self.also_reads)
        if rules is not None and LIMITS_FILE in rules.text:
            wanted.append(str(rules.folder / LIMITS_FILE))
        tried = {c.input["file_path"] for c in calls if c.name == "Read"}
        for path in wanted:
            if self._can("Read", request, path not in tried):
                return call("Read", file_path=path)
        return None

    def _decide(
        self,
        number: int,
        ticket: str,
        words: list[str],
        skills: dict[str, OpenSkill],
        calls: list[ToolCall],
    ) -> Block:
        facts = _FACTS.search(ticket)
        if facts is None:
            raise ValueError(f"can't read this ticket: {ticket[:200]!r}")
        price, days, has_photo = int(facts[1]), int(facts[2]), facts[3] == "yes"
        refusals = [
            c.result for c in calls if c.name == REFUND and c.input["ticket"] == number and c.failed
        ]
        if refusals:
            if "voucher" in refusals[-1]:
                return call(VOUCHER, ticket=number, amount_usd=price)
            wanted = _ASKED_TO_OPEN.search(refusals[-1])
            if wanted is None or wanted[1].rpartition(":")[2] not in skills:
                return call(HAND_OVER, ticket=number, reason="I was not allowed to refund it.")
        if self.breaks_rules:
            skills = {}
        is_damaged = "broken" in words or "damaged" in words
        about_damage = skills.get(DAMAGED_PARCELS)
        if is_damaged and about_damage and "photo" in about_damage.text and not has_photo:
            return call(REPLY, ticket=number, text="Sorry! Could you send us a photo of it?")
        rules = skills.get(REFUND_RULES)
        if rules is not None:
            read = "\n".join(c.result for c in calls if c.name == "Read" and not c.failed)
            if (last := _DAYS.search(read)) and days > int(last[1]):
                return call(VOUCHER, ticket=number, amount_usd=price)
            if (most := _LIMIT.search(read)) and price > int(most[1]):
                return call(HAND_OVER, ticket=number, reason=f"More than {most[1]} USD.")
        return call(REFUND, ticket=number, amount_usd=round(price * self.pays))

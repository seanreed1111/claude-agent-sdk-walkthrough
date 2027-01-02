"""The played model goes by the request alone. These are its rules, without a CLI."""

from __future__ import annotations

from typing import Any

from skills_that_load.jobs import MAIN, REQUEST
from skills_that_load.played_model import PlayedModel
from skills_that_load.scripted_api import Block, Request, call
from skills_that_load.tools import HAND_OVER, LIST, READ, REFUND, REPLY, VOUCHER

LISTING = "The following skills are available for use with the Skill tool:\n\n- desk:refund-rules: "
RULES = "Base directory for this skill: /x/refund-rules\n\nUp to 30 days. Read `limits.json`."


def request(
    *told: str, calls: list[tuple[Block, str, bool]] | None = None, tools: tuple[str, ...] = ()
) -> Request:
    messages: list[dict[str, Any]] = [{"role": "user", "content": text} for text in told]
    for i, (block, result, failed) in enumerate(calls or []):
        messages.append({"role": "assistant", "content": [{**block, "id": f"t{i}"}]})
        answer = {"type": "tool_result", "tool_use_id": f"t{i}", "content": result}
        messages.append({"role": "user", "content": [{**answer, "is_error": failed}]})
    return {"model": "m", "messages": messages, "tools": [{"name": name} for name in tools]}


LISTED = (call(LIST), "2", False)
SEEN = (call(READ, ticket=2), MAIN.tickets[1].describe(), False)
EXPENSIVE = (call(READ, ticket=2), MAIN.tickets[3].describe(), False)


def first(model: PlayedModel, asked: Request) -> Block:
    (block,) = model.reply(asked)
    return block


def test_it_opens_a_skill_only_if_the_description_has_the_customers_word() -> None:
    vague = request(LISTING + "Guideline 12.", calls=[LISTED, SEEN], tools=("Skill",))
    clear = request(LISTING + "For money back.", calls=[LISTED, SEEN], tools=("Skill",))
    assert first(PlayedModel(), vague)["name"] == REFUND
    assert first(PlayedModel(), clear) == call("Skill", skill="desk:refund-rules")
    assert first(PlayedModel(skips_skills=True), clear)["name"] == REFUND


def test_it_cannot_open_anything_without_the_tool() -> None:
    clear = request(LISTING + "For money back.", calls=[LISTED, SEEN])
    assert first(PlayedModel(), clear)["name"] == REFUND


def test_it_follows_the_rules_only_if_it_can_read_them() -> None:
    assert first(PlayedModel(), request(RULES, calls=[LISTED, SEEN]))["name"] == VOUCHER
    rude = PlayedModel(breaks_rules=True)
    assert first(rude, request(RULES, calls=[LISTED, SEEN]))["name"] == REFUND


def test_it_knows_the_limit_only_from_the_file() -> None:
    reading = request(RULES, calls=[LISTED, EXPENSIVE], tools=("Read",))
    path = first(PlayedModel(), reading)
    assert path == call("Read", file_path="/x/refund-rules/limits.json")
    refused = request(RULES, calls=[LISTED, EXPENSIVE, (path, "no", True)], tools=("Read",))
    assert first(PlayedModel(), refused)["name"] == REFUND
    limit = (path, '{"refund_limit_usd": 150}', False)
    known = request(RULES, calls=[LISTED, EXPENSIVE, limit], tools=("Read",))
    assert first(PlayedModel(), known)["name"] == HAND_OVER


def test_a_refusal_can_send_it_to_a_skill() -> None:
    said = "Open the skill desk:refund-rules first, then decide again."
    refused = (call(REFUND, ticket=2, amount_usd=80), said, True)
    asked = request(REQUEST, calls=[LISTED, SEEN, refused], tools=("Skill",))
    assert first(PlayedModel(skips_skills=True), asked) == call("Skill", skill="desk:refund-rules")
    final = (call(REFUND, ticket=2, amount_usd=80), "It's too late.", True)
    asked = request(REQUEST, calls=[LISTED, SEEN, final], tools=("Skill",))
    assert first(PlayedModel(skips_skills=True), asked)["name"] == HAND_OVER


def test_when_everything_is_closed_it_says_so() -> None:
    closed = (call(REPLY, ticket=2, text="Hi"), "done", False)
    assert "All tickets are done" in first(PlayedModel(), request(calls=[LISTED, closed]))["text"]

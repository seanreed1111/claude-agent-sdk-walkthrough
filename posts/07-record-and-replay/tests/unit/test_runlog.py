"""The generic package on its own: redaction, matching, storage and rules, with no agent."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from runlog.events import AnyEvent, Fact, ToolFinished, ToolRequested
from runlog.redact import MASK, Redactor
from runlog.rules import GENERIC_RULES, find
from runlog.store import FolderRunLog
from runlog.wire import Conversations, fingerprints, sse, swap_text

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def new_log(folder: Path) -> FolderRunLog:
    log = FolderRunLog(folder / "a")
    log.begin()
    return log


def fact(**data: Any) -> Fact:
    return Fact(at=NOW, name="n", data=data)


# --- Redaction -------------------------------------------------------------------------------


def test_a_secret_with_a_quote_in_it_is_found_in_parsed_json() -> None:
    secret = 'FAKEFAKEFAKE"\\n-x'
    clean = Redactor([SecretStr(secret)]).json({"a": [f"see {secret}!"], secret: 1})
    assert clean == {"a": [f"see {MASK}!"], MASK: 1}


@pytest.mark.parametrize(
    "text",
    [
        "sk-ant-api03-FAKEFAKEFAKE",
        "ghp_FAKEFAKEFAKEFAKEFAKEFAKE",
        "Authorization: Bearer FAKEFAKEFAKEFAKEFAKE",
        "-----BEGIN RSA PRIVATE KEY-----\nFAKEFAKEFAKE\n-----END RSA PRIVATE KEY-----",
    ],
)
def test_common_key_shapes_are_found(text: str) -> None:
    assert "FAKEFAKEFAKE" not in Redactor().text(text)


def test_an_ordinary_password_in_a_file_is_not_found() -> None:
    """The limit of this approach, pinned down."""
    assert "hunter-FAKEFAKEFAKE" in Redactor().text("password = 'hunter-FAKEFAKEFAKE'")


# --- Storage ---------------------------------------------------------------------------------


def test_a_line_cut_off_by_a_crash_is_dropped_and_a_broken_one_is_not(tmp_path: Path) -> None:
    log = new_log(tmp_path)
    log.append(fact(text="line\u2028separator"))
    log.append(fact(x=2))
    path = log.folder / "events.jsonl"
    whole = path.read_text()
    path.write_text(whole[:-10])
    assert [e.data for e in log.events() if isinstance(e, Fact)] == [
        {"text": "line\u2028separator"}
    ]
    path.write_text("{broken}\n" + whole)
    with pytest.raises(ValueError):
        log.events()


def test_the_same_text_is_stored_once_and_bytes_survive(tmp_path: Path) -> None:
    log = new_log(tmp_path)
    text = b"caf\xe9".decode("utf-8", errors="surrogateescape")
    assert log.put(text) == log.put(text)
    assert log.get(log.put(text)).encode("utf-8", errors="surrogateescape") == b"caf\xe9"


# --- Matching --------------------------------------------------------------------------------


def request(first: str, *answers: Any, **more: Any) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [{"role": "user", "content": first}]
    for answer in answers:
        messages += [{"role": "assistant", "content": answer}, {"role": "user", "content": "ok"}]
    return {"model": "m", "system": [], "tools": [], "messages": messages, **more}


def use(call_id: str) -> list[dict[str, Any]]:
    return [{"type": "tool_use", "id": call_id, "name": "Read", "input": {}}]


def test_two_conversations_with_the_same_words_stay_apart() -> None:
    talks = Conversations("/w")
    for call_id in ("a", "b"):
        number, _ = talks.place(request("same"))
        talks.answered(number, {"content": use(call_id)})
    assert talks.place(request("same", use("b"))) == (1, 1)
    assert talks.place(request("same", use("a"))) == (0, 1)


def test_a_rewritten_history_still_belongs_to_its_conversation() -> None:
    talks = Conversations("/w")
    number, _ = talks.place(request("first"))
    talks.answered(number, {"content": use("a")})
    assert talks.place(request("first", "a summary of what came before")) == (0, 1)


def test_fingerprints_ignore_noise_and_name_the_part_that_changed() -> None:
    def results(*ids: str) -> list[dict[str, Any]]:
        return [{"type": "tool_result", "tool_use_id": i, "content": "x"} for i in ids]

    def body(folder: str, day: str, user: str, order: tuple[str, str], tools: Any) -> Any:
        return {
            "model": "m",
            "metadata": {"user_id": user},
            "system": [{"type": "text", "text": f"x-anthropic-billing-header: {user}"}],
            "tools": tools,
            "messages": [
                {"role": "user", "content": f"in {folder}. Today's date is {day}."},
                {"role": "user", "content": results(*order)},
            ],
        }

    one = fingerprints(body("/a", "2026-01-01", "u", ("1", "2"), []), "/a")
    two = fingerprints(body("/b", "2026-02-02", "v", ("2", "1"), []), "/b")
    assert one == two
    three = fingerprints(body("/b", "2026-02-02", "v", ("2", "1"), [{"name": "Read"}]), "/b")
    assert {name for name in one if one[name] != three[name]} == {"tools"}


def test_signed_thinking_is_never_rewritten() -> None:
    thought = {"type": "thinking", "thinking": "in /old", "signature": "s"}
    text = {"type": "text", "text": "in /old"}
    assert swap_text([thought, text], "/old", "/new") == [thought, {**text, "text": "in /new"}]


def test_a_stored_answer_becomes_a_stream_again() -> None:
    response = {
        "id": "msg_1",
        "content": [
            {"type": "thinking", "thinking": "hm", "signature": "s"},
            {"type": "text", "text": "hi"},
            {"type": "tool_use", "id": "t", "name": "Read", "input": {"a": 1}},
        ],
        "stop_reason": "tool_use",
        "usage": {"output_tokens": 3},
    }
    events = [json.loads(chunk.split("data: ")[1]) for chunk in sse(response)]
    assert events[0]["message"]["content"] == [] and events[-1] == {"type": "message_stop"}
    deltas = [e["delta"] for e in events if e["type"] == "content_block_delta"]
    assert deltas == [
        {"type": "thinking_delta", "thinking": "hm"},
        {"type": "signature_delta", "signature": "s"},
        {"type": "text_delta", "text": "hi"},
        {"type": "input_json_delta", "partial_json": '{"a": 1}'},
    ]
    assert events[-2]["delta"]["stop_reason"] == "tool_use"


# --- Rules -----------------------------------------------------------------------------------


def calls(*versions: str, is_finished: bool = True) -> list[AnyEvent]:
    events: list[AnyEvent] = []
    for i, version in enumerate(versions):
        same = {"call_id": str(i), "tool": "Read", "at": NOW, "version": version}
        events.append(ToolRequested(seq=2 * i, input={}, is_done=False, **same))
        if is_finished:
            done = ToolFinished(seq=2 * i + 1, output="", milliseconds=1, **same)
            events.append(done)
    return events


def test_a_repeat_counts_only_on_the_same_files_and_only_if_it_ran() -> None:
    assert [f.code for f in find(calls("v", "v", "v"), GENERIC_RULES)] == ["REPEATED_CALL"]
    assert find(calls("v", "v", "w", "w"), GENERIC_RULES) == []
    assert find(calls("v", "v", "v", is_finished=False), GENERIC_RULES) == []

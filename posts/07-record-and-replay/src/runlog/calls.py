"""Turns the CLI's own request files into a list of model calls.

With ``OTEL_LOG_RAW_API_BODIES=file:DIR`` the CLI writes every request before it sends it, and
every answer when it is complete. Nothing sits between the agent and the API, and the files
are still there after a crash. They do hold whatever the agent saw, secrets included, so they
are read once, cleaned, and deleted.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from typing import Any

from runlog.events import ModelCall, RunStarted, Thinking
from runlog.redact import Redactor
from runlog.store import RunLog
from runlog.wire import BLANKED, Body, Conversations, fingerprints

NO_FOLDER = "\0"


def ingest(log: RunLog, redactor: Redactor) -> list[ModelCall]:
    """Read the raw files into ``calls.jsonl``. Safe to run after a crash."""
    if not log.raw.exists():
        return log.calls()
    events = log.events()
    folder = next((e.folder for e in events if isinstance(e, RunStarted)), NO_FOLDER)
    thoughts = {e.signature: e.text for e in events if isinstance(e, Thinking)}
    answered: list[dict[str, Any]] = []
    index = log.raw / "index.jsonl"
    if index.exists():
        for line in index.read_text(encoding="utf-8").split("\n"):
            try:
                answered.append(json.loads(line))
            except ValueError:  # empty, or cut off by a crash
                continue
    # By the time they were asked. Agents that work side by side are numbered in this order,
    # and a replay meets them in the same one.
    answered = [a for a in answered if (log.raw / a["request_file"]).exists()]
    answered.sort(key=lambda a: (log.raw / a["request_file"]).stat().st_mtime_ns)
    bodies = {path.name: json.loads(path.read_bytes()) for path in _complete(log)}
    conversations = Conversations(folder)
    calls: list[ModelCall] = []
    # A request without an answer failed, and was sent again. Count those by what they asked.
    unanswered = Counter(
        _question(body, folder)
        for name, body in bodies.items()
        if name.endswith(".request.json") and name not in {a["request_file"] for a in answered}
    )
    for entry in answered:
        request, response = bodies.get(entry["request_file"]), bodies.get(entry["response_file"])
        if request is None or response is None:
            continue
        conversation, position = conversations.place(request)
        conversations.answered(conversation, response)
        response, has_all_thinking = _with_thinking(redactor.json(response), thoughts)
        request = redactor.json(request)
        request.pop("metadata", None)  # an id of this machine, of no use here
        calls.append(
            ModelCall(
                conversation=conversation,
                position=position,
                at=datetime.fromisoformat(entry["timestamp"]),
                parts=fingerprints(request, folder),
                request=log.put(json.dumps(request)),
                response=log.put(json.dumps(response)),
                message_id=response.get("id"),
                failed_attempts=unanswered.pop(_question(bodies[entry["request_file"]], folder), 0),
                has_all_thinking=has_all_thinking,
            )
        )
    log.save_calls(calls)
    log.drop_raw()
    return calls


def _complete(log: RunLog) -> list[Any]:
    def is_json(path: Any) -> bool:
        try:
            json.loads(path.read_bytes())
        except ValueError:
            return False
        return True

    return [path for path in sorted(log.raw.glob("*.json")) if is_json(path)]


def _question(request: Body, folder: str) -> str:
    return fingerprints(request, folder)["messages"]


def _with_thinking(response: Body, thoughts: dict[str, str]) -> tuple[Body, bool]:
    """Put back the thinking text that the CLI blanked out, found by its signature."""
    is_complete, content = True, []
    for block in response.get("content") or []:
        if block.get("type") == "thinking" and block.get("thinking") == BLANKED:
            text = thoughts.get(block.get("signature", ""))
            is_complete = is_complete and text is not None
            block = {**block, "thinking": text or ""}
        content.append(block)
    return {**response, "content": content}, is_complete

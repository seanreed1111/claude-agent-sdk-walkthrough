"""A scripted stand-in for the Claude API, on localhost.

The offline tests in ``tests/integration`` start the real Claude Code CLI that ships
inside the SDK and point it here with ``ANTHROPIC_BASE_URL``. So the agent loop is real
and ``requests`` holds exactly what a model would have been sent. Only the model's
decisions are scripted: one list of content blocks per request.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable
from contextlib import AbstractContextManager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

Block = dict[str, Any]


def say(text: str) -> Block:
    return {"type": "text", "text": text}


def call(name: str, **tool_input: Any) -> Block:
    return {"type": "tool_use", "name": name, "input": tool_input}


def _events(turn: list[Block], number: int, model: str) -> Iterable[dict[str, Any]]:
    """One streamed Messages API reply holding the scripted blocks."""
    usage = {"input_tokens": 10, "output_tokens": 1}
    message: dict[str, Any] = {
        "id": f"msg_{number}",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": usage,
    }
    yield {"type": "message_start", "message": message}
    for i, block in enumerate(turn):
        if block["type"] == "text":
            start, delta = say(""), {"type": "text_delta", "text": block["text"]}
        else:
            start = {**block, "id": f"toolu_{number}_{i}", "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        yield {"type": "content_block_start", "index": i, "content_block": start}
        yield {"type": "content_block_delta", "index": i, "delta": delta}
        yield {"type": "content_block_stop", "index": i}
    stop = "tool_use" if any(b["type"] == "tool_use" for b in turn) else "end_turn"
    yield {
        "type": "message_delta",
        "delta": {"stop_reason": stop, "stop_sequence": None},
        "usage": {"output_tokens": 20},
    }
    yield {"type": "message_stop"}


class ScriptedApi(AbstractContextManager["ScriptedApi"]):
    """Replies to each ``POST /v1/messages`` with the next scripted turn."""

    def __init__(self, turns: Iterable[list[Block]]) -> None:
        self.turns = list(turns)
        self.requests: list[dict[str, Any]] = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                if self.path.partition("?")[0] != "/v1/messages" or not api.turns:
                    self.send_error(404)
                    return
                api.requests.append(body)
                events = _events(api.turns.pop(0), len(api.requests), body["model"])
                payload = "".join(
                    f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events
                ).encode()
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> ScriptedApi:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def last_messages(self, count: int = 2) -> list[dict[str, Any]]:
        """The newest messages the model was sent, as the CLI sent them."""
        messages: list[dict[str, Any]] = self.requests[-1]["messages"]
        return messages[-count:]

"""A scripted stand-in for the Claude API, on localhost.

The offline tests in ``tests/integration`` start the real Claude Code CLI that ships
inside the SDK and point it here with ``ANTHROPIC_BASE_URL``. So the agent loop, the
subagents, the hooks and the schema checks are all real. Only the model's decisions are
scripted: a function from the request to a list of content blocks, or to an HTTP error.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

Block = dict[str, Any]
ERROR_BODY = json.dumps(
    {"type": "error", "error": {"type": "invalid_request_error", "message": "scripted error"}}
).encode()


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
        elif block["type"] == "thinking":
            start = {"type": "thinking", "thinking": "", "signature": ""}
            yield {"type": "content_block_start", "index": i, "content_block": start}
            delta = {"type": "thinking_delta", "thinking": block["thinking"]}
            yield {"type": "content_block_delta", "index": i, "delta": delta}
            delta = {"type": "signature_delta", "signature": block["signature"]}
            yield {"type": "content_block_delta", "index": i, "delta": delta}
            yield {"type": "content_block_stop", "index": i}
            continue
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
    """Answers each ``POST /v1/messages`` with what the model function returns."""

    def __init__(self, model: Callable[[dict[str, Any]], list[Block] | int]) -> None:
        self.requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()  # subagents call side by side
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                if self.path.partition("?")[0] != "/v1/messages":
                    self.send_error(404)
                    return
                with api.lock:
                    api.requests.append(body)
                    number = len(api.requests)
                turn = model(body)
                if isinstance(turn, int):
                    self._send(turn, "application/json", ERROR_BODY)
                    return
                events = _events(turn, number, body["model"])
                payload = "".join(
                    f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events
                ).encode()
                self._send(200, "text/event-stream", payload)

            def _send(self, status: int, content_type: str, payload: bytes) -> None:
                self.send_response(status)
                self.send_header("content-type", content_type)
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

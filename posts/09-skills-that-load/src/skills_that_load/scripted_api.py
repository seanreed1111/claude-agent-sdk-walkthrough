"""A stand-in for the Claude API, on localhost.

The lab starts the real Claude Code CLI that ships inside the SDK and points it here. So the
agent loop, the skills, the permissions and the hooks are real. Only the model's decisions are
scripted, by a ``ScriptedModel``.

It's the same file as in post 8, with one addition: it remembers which other addresses were called.
"""

from __future__ import annotations

import contextlib
import json
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Protocol, Self

Block = dict[str, Any]
Request = dict[str, Any]
CHARACTERS_PER_TOKEN = 4  # a rough rule. The real tokenizer isn't needed here


def say(text: str) -> Block:
    return {"type": "text", "text": text}


def call(tool: str, /, **tool_input: Any) -> Block:
    return {"type": "tool_use", "name": tool, "input": tool_input}


@dataclass(frozen=True)
class ApiError:
    """An HTTP error in place of a model turn."""

    status: int
    message: str


class ScriptedModel(Protocol):
    """Decides what "the model" does next, from the request the CLI sent."""

    def reply(self, request: Request) -> list[Block] | ApiError: ...


def _tokens(value: Any) -> int:
    return len(json.dumps(value)) // CHARACTERS_PER_TOKEN


def _events(blocks: list[Block], number: int, request: Request) -> Iterator[dict[str, Any]]:
    """The reply as the stream of events the Messages API sends."""
    message: dict[str, Any] = {
        "id": f"msg_{number}",
        "type": "message",
        "role": "assistant",
        "model": request["model"],
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": _tokens(request), "output_tokens": 1},
    }
    yield {"type": "message_start", "message": message}
    for i, block in enumerate(blocks):
        if block["type"] == "text":
            start, delta = say(""), {"type": "text_delta", "text": block["text"]}
        else:
            start = {**block, "id": f"toolu_{number}_{i}", "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        yield {"type": "content_block_start", "index": i, "content_block": start}
        yield {"type": "content_block_delta", "index": i, "delta": delta}
        yield {"type": "content_block_stop", "index": i}
    calls_tool = any(block["type"] == "tool_use" for block in blocks)
    yield {
        "type": "message_delta",
        "delta": {"stop_reason": "tool_use" if calls_tool else "end_turn", "stop_sequence": None},
        "usage": {"output_tokens": _tokens(blocks)},
    }
    yield {"type": "message_stop"}


class _Server(ThreadingHTTPServer):
    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exception(), ConnectionError):  # the CLI was stopped meanwhile
            super().handle_error(request, client_address)


class ScriptedApi:
    """Answers ``POST /v1/messages`` and keeps every request, so you can read what was sent."""

    def __init__(self, model: ScriptedModel) -> None:
        self.requests: list[Request] = []
        self.other_calls: list[str] = []  # the path of each call that isn't for a model
        self.crashes: list[Exception] = []  # a bug in the scripted model, which the CLI would hide
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                pass

            def _send(self, status: int, content_type: str, payload: bytes) -> None:
                self.send_response(status)
                self.send_header("content-type", content_type)
                self.send_header("content-length", str(len(payload)))
                self.send_header("x-should-retry", "false")
                with contextlib.suppress(ConnectionError):
                    self.end_headers()
                    self.wfile.write(payload)

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                path = self.path.partition("?")[0]
                if path != "/v1/messages":
                    api.other_calls.append(path)
                    self.send_error(404)
                    return
                api.requests.append(body)
                number = len(api.requests)
                try:
                    reply = model.reply(body)
                except Exception as exc:
                    api.crashes.append(exc)
                    reply = ApiError(500, f"the scripted model crashed: {exc!r}")
                if isinstance(reply, ApiError):
                    error = {"type": "invalid_request_error", "message": reply.message}
                    payload = json.dumps({"type": "error", "error": error}).encode()
                    self._send(reply.status, "application/json", payload)
                    return
                stream = "".join(
                    f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
                    for event in _events(reply, number, body)
                )
                self._send(200, "text/event-stream", stream.encode())

        self._server = _Server(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()

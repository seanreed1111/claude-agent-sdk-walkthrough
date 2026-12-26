"""A stand-in for the Claude API, on localhost.

The lab starts the real Claude Code CLI that ships inside the SDK and points it here. So
the agent loop, the permission checks and the hooks are real. Only the model's decisions
are scripted, by a ``ScriptedModel``.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Protocol, Self

Block = dict[str, Any]
Request = dict[str, Any]


def say(text: str) -> Block:
    return {"type": "text", "text": text}


def call(tool: str, **tool_input: Any) -> Block:
    return {"type": "tool_use", "name": tool, "input": tool_input}


@dataclass(frozen=True)
class Reply:
    """One model turn. ``stop_reason`` is worked out from the blocks unless you set it."""

    blocks: list[Block]
    stop_reason: str | None = None


@dataclass(frozen=True)
class ApiError:
    """An HTTP error in place of a model turn, such as a rejected key."""

    status: int
    message: str


class ScriptedModel(Protocol):
    """Decides what "the model" does next, from the request the CLI sent."""

    def reply(self, request: Request) -> Reply | ApiError: ...


def offered_tools(request: Request) -> set[str]:
    return {tool["name"] for tool in request.get("tools", [])}


def _events(reply: Reply, number: int, model: str) -> Iterator[dict[str, Any]]:
    """The reply as the stream of events the Messages API sends."""
    message: dict[str, Any] = {
        "id": f"msg_{number}",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 1000, "output_tokens": 1},
    }
    yield {"type": "message_start", "message": message}
    for i, block in enumerate(reply.blocks):
        if block["type"] == "text":
            start, delta = say(""), {"type": "text_delta", "text": block["text"]}
        else:
            start = {**block, "id": f"toolu_{number}_{i}", "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        yield {"type": "content_block_start", "index": i, "content_block": start}
        yield {"type": "content_block_delta", "index": i, "delta": delta}
        yield {"type": "content_block_stop", "index": i}
    calls_tool = any(block["type"] == "tool_use" for block in reply.blocks)
    stop = reply.stop_reason or ("tool_use" if calls_tool else "end_turn")
    yield {
        "type": "message_delta",
        "delta": {"stop_reason": stop, "stop_sequence": None},
        "usage": {"output_tokens": 100},
    }
    yield {"type": "message_stop"}


class ScriptedApi(AbstractContextManager["ScriptedApi"]):
    """Answers ``POST /v1/messages`` and keeps every request, so you can read what was sent."""

    def __init__(self, model: ScriptedModel) -> None:
        self.requests: list[Request] = []
        self.keys: list[str | None] = []  # the API key each request came with
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                pass

            def _send(self, status: int, content_type: str, payload: bytes) -> None:
                self.send_response(status)
                self.send_header("content-type", content_type)
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                if self.path.partition("?")[0] != "/v1/messages":
                    self.send_error(404)
                    return
                api.requests.append(body)
                api.keys.append(self.headers.get("x-api-key"))
                reply = model.reply(body)
                if isinstance(reply, ApiError):
                    error = {"type": "invalid_request_error", "message": reply.message}
                    payload = json.dumps({"type": "error", "error": error}).encode()
                    self._send(reply.status, "application/json", payload)
                    return
                events = _events(reply, len(api.requests), body["model"])
                stream = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
                self._send(200, "text/event-stream", stream.encode())

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()

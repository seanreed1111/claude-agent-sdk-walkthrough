"""A scripted stand-in for the Claude API, on localhost.

The offline tests in ``tests/integration`` start the real Claude Code CLI that ships
inside the SDK and point it here with ``ANTHROPIC_BASE_URL``. So sessions, hooks, limits
and interrupts are all real. Only the model is scripted: a function from the request to a
list of content blocks, or to an HTTP error. It has to be a function and not a list,
because the runs of several users overlap.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

Block = dict[str, Any]
Body = dict[str, Any]
Model = Callable[[Body], list[Block] | int]
ERROR_BODY = json.dumps(
    {"type": "error", "error": {"type": "invalid_request_error", "message": "RAW-API-ERROR"}}
).encode()


def say(text: str) -> Block:
    return {"type": "text", "text": text}


def write_slowly(words: int, pause: float = 0.1, word: str = "word ") -> Block:
    """A reply that takes ``words * pause`` seconds to write."""
    return {"type": "slow_text", "words": [word] * words, "pause": pause}


def call(name: str, /, **tool_input: Any) -> Block:
    return {"type": "tool_use", "name": name, "input": tool_input}


def _blocks(message: dict[str, Any]) -> list[Block]:
    content = message["content"]
    return [say(content)] if isinstance(content, str) else content


def _is_written_by_the_user(block: Block) -> bool:
    """Claude Code adds notes of its own: "<system-reminder>", "[Request interrupted ...]"."""
    return block["type"] == "text" and not block["text"].startswith(("<", "[Request"))


def user_texts(body: Body) -> list[str]:
    """What the user wrote, over the whole conversation, as this request shows it."""
    blocks = [b for m in body["messages"] if m["role"] == "user" for b in _blocks(m)]
    return [block["text"] for block in blocks if _is_written_by_the_user(block)]


def tool_results(body: Body) -> list[str]:
    """What tools returned since the user's last message."""
    found: list[str] = []
    for message in body["messages"]:
        blocks = _blocks(message) if message["role"] == "user" else []
        if any(_is_written_by_the_user(block) for block in blocks):
            found = []
        found += [json.dumps(b["content"]) for b in blocks if b["type"] == "tool_result"]
    return found


def repeat_what_you_know(body: Body) -> list[Block]:
    """The default model: its answer is every message of the conversation it was sent."""
    return [say(" | ".join(user_texts(body)))]


def _events(turn: list[Block], number: int, model: str) -> Iterable[dict[str, Any]]:
    """One streamed Messages API reply holding the scripted blocks."""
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
    for i, block in enumerate(turn):
        pause = block.get("pause", 0)
        if block["type"] == "tool_use":
            start = {**block, "id": f"toolu_{number}_{i}", "input": {}}
            deltas = [{"type": "input_json_delta", "partial_json": json.dumps(block["input"])}]
        else:
            start = say("")
            words = block.get("words") or [block["text"]]
            deltas = [{"type": "text_delta", "text": word} for word in words]
        yield {"type": "content_block_start", "index": i, "content_block": start}
        for delta in deltas:
            time.sleep(pause)
            yield {"type": "content_block_delta", "index": i, "delta": delta}
        yield {"type": "content_block_stop", "index": i}
    stop = "tool_use" if any(b["type"] == "tool_use" for b in turn) else "end_turn"
    yield {
        "type": "message_delta",
        "delta": {"stop_reason": stop, "stop_sequence": None},
        "usage": {"output_tokens": 100},
    }
    yield {"type": "message_stop"}


class ScriptedApi(AbstractContextManager["ScriptedApi"]):
    """Answers each ``POST /v1/messages`` with what ``model`` returns for it."""

    def __init__(self, model: Model = repeat_what_you_know) -> None:
        self.model = model
        self.requests: list[Body] = []
        self.lock = threading.Lock()
        api = self

        class Handler(BaseHTTPRequestHandler):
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
                turn = api.model(body)
                if isinstance(turn, int):
                    self.send_response(turn)
                    self.send_header("content-type", "application/json")
                    self.end_headers()
                    self.wfile.write(ERROR_BODY)
                    return
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                try:
                    for event in _events(turn, number, body["model"]):
                        line = f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
                        self.wfile.write(line.encode())
                        self.wfile.flush()
                except OSError:
                    pass  # the CLI hung up

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> ScriptedApi:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def env(self) -> dict[str, str]:
        """What the CLI needs to talk to this server instead of the real one."""
        return {
            "ANTHROPIC_BASE_URL": self.url,
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_MAX_RETRIES": "0",
        }

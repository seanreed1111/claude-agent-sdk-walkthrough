"""The CLI's own OpenTelemetry traces carry our run id, so both can be looked at together."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from runlog.events import RunStarted
from tests import scripts
from tests.fakes import FakePerson, ScriptedModels
from tests.harness import FixHarness

pytestmark = pytest.mark.anyio


class Collector:
    """Accepts OTLP over HTTP as JSON, and keeps the spans."""

    def __init__(self) -> None:
        self.spans: list[dict[str, Any]] = []
        spans = self.spans

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                for resource in body.get("resourceSpans", []):
                    for scope in resource["scopeSpans"]:
                        spans.extend(scope["spans"])
                self.send_response(200)
                self.send_header("content-length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


async def test_spans_join_the_record_by_run_id(harness: FixHarness) -> None:
    collector = Collector()
    try:
        run = await harness.run(
            ScriptedModels(scripts.GOOD_AGENT, scripts.GOOD_REVIEWER),
            person=FakePerson(True),
            is_recorded=True,
            sends_telemetry=True,
            otlp_endpoint=collector.url,
        )
    finally:
        collector.close()
    assert run.log is not None
    started = run.log.events()[0]
    assert isinstance(started, RunStarted)
    assert {span["traceId"] for span in collector.spans} == {started.run_id}
    names = {span["name"] for span in collector.spans}
    assert {"claude_code.interaction", "claude_code.llm_request", "claude_code.tool"} <= names
    assert "order_emails" not in json.dumps(collector.spans)  # no paths, inputs or contents

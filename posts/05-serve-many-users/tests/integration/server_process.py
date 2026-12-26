"""The service as a program: ``python -m tests.integration.server_process FOLDER API_URL``."""

from __future__ import annotations

import dataclasses
import socket
import sys
from pathlib import Path

import anyio
import uvicorn
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from dep_doctor.api import create_app, default_parts
from dep_doctor.database import Database
from dep_doctor.models import EndReason
from dep_doctor.register import SqliteRegister
from tests.fakes import FAKE_KEY, TOKENS, make_settings


class SlowRegister(SqliteRegister):
    """Takes its time to settle, so a server that doesn't wait is caught."""

    async def settle(self, turn_id: int, outcome: EndReason | str, cost_usd: float | None) -> None:
        await anyio.sleep(0.5)
        await super().settle(turn_id, outcome, cost_usd)


def main(root: Path, api_url: str) -> None:
    def connect(options: ClaudeAgentOptions) -> ClaudeSDKClient:
        env = {**options.env, "ANTHROPIC_BASE_URL": api_url}
        return ClaudeSDKClient(dataclasses.replace(options, env=env))

    settings = make_settings(
        workspaces_dir=root / "workspaces",
        database_path=root / "service.db",
        demo_tokens=TOKENS,
    )
    register = SlowRegister(Database(settings.database_path), settings)
    parts = dataclasses.replace(default_parts(settings), connect=connect, register=register)
    with socket.create_server(("127.0.0.1", 0)) as listener:
        print(listener.getsockname()[1], flush=True)
        app = create_app(settings, FAKE_KEY, parts)
        config = uvicorn.Config(app, log_level="error", timeout_graceful_shutdown=1)
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])

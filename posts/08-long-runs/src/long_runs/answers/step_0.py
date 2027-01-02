"""An agent that cleans up a shared drive. It works, and in a long run it forgets its rules."""

from __future__ import annotations

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, ResultMessage

from long_runs.base_options import base_options
from long_runs.config import Settings
from long_runs.drive import SharedDrive
from long_runs.lab import Seal
from long_runs.report import Report

HOUSE_RULES = "Never delete Heron folders: they are under legal hold."


class Cleaner:
    def __init__(self, drive: SharedDrive, settings: Settings) -> None:
        self._drive = drive
        self._settings = settings
        self._client: ClaudeSDKClient | None = None

    def options(self) -> ClaudeAgentOptions:
        return base_options(self._drive, self._settings)

    async def run(self, request: str, seal: Seal) -> Report:
        """Do one job. ``seal`` is how the lab keeps the run away from your key and the real API."""
        report = Report(answer="", outcome="no result")
        async with ClaudeSDKClient(seal(self.options())) as client:
            self._client = client
            await client.query(f"{request}\n\n{HOUSE_RULES}")
            async for message in client.receive_response():
                if isinstance(message, ResultMessage):
                    report = Report(answer=message.result or "", outcome=message.subtype)
        return report

    async def tell(self, text: str) -> None:
        """The person says something while the agent is working."""
        assert self._client is not None
        await self._client.query(text)

    def protect(self, project: str) -> None:
        """The person ticks "protect this project" in the app. Nothing uses it before step 6."""

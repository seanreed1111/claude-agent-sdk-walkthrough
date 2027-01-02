"""An agent that answers a shop's tickets. It works, and it never opens its skills."""

from __future__ import annotations

from dataclasses import replace

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, ResultMessage

from skills_that_load.base_options import base_options
from skills_that_load.config import Settings
from skills_that_load.desk import HelpDesk
from skills_that_load.lab import Seal
from skills_that_load.report import Report


class Agent:
    def __init__(self, desk: HelpDesk, settings: Settings) -> None:
        self._desk = desk
        self._settings = settings

    def options(self) -> ClaudeAgentOptions:
        # The skills are in the folder "skills", next to this file.
        return replace(base_options(self._desk, self._settings), skills="all")

    async def run(self, request: str, seal: Seal) -> Report:
        """Do one job. ``seal`` is how the lab keeps the run away from your key and the real API."""
        report = Report(answer="", outcome="no result")
        async with ClaudeSDKClient(seal(self.options())) as client:
            await client.query(request)
            async for message in client.receive_response():
                if isinstance(message, ResultMessage):
                    report = Report(answer=message.result or "", outcome=message.subtype)
        return report

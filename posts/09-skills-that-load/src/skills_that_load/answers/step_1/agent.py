"""Step 1: the skills come with the program, as a plugin, and the model is told about them."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, ResultMessage

from skills_that_load.base_options import base_options
from skills_that_load.config import Settings
from skills_that_load.desk import HelpDesk
from skills_that_load.lab import Seal
from skills_that_load.report import Report

HERE = Path(__file__).resolve().parent  # also the plugin: .claude-plugin/plugin.json and skills/
SKILLS = ["desk:refund-rules", "desk:damaged-parcels"]


class Agent:
    def __init__(self, desk: HelpDesk, settings: Settings) -> None:
        self._desk = desk
        self._settings = settings

    def options(self) -> ClaudeAgentOptions:
        return replace(
            base_options(self._desk, self._settings),
            plugins=[{"type": "local", "path": str(HERE)}],
            tools=["Skill"],  # without this tool, the model isn't even told that there are skills
            skills=SKILLS,  # by name. "all" would add the ones that Claude Code brings along
        )

    async def run(self, request: str, seal: Seal) -> Report:
        """Do one job. ``seal`` is how the lab keeps the run away from your key and the real API."""
        report = Report(answer="", outcome="no result")
        async with ClaudeSDKClient(seal(self.options())) as client:
            await client.query(request)
            async for message in client.receive_response():
                if isinstance(message, ResultMessage):
                    report = Report(answer=message.result or "", outcome=message.subtype)
        return report

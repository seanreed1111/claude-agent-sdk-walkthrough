"""Step 6 and the SDK's own ``resume``. The obvious way, and not enough."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

from claude_agent_sdk import ClaudeAgentOptions

from long_runs.answers import step_6
from long_runs.config import Settings
from long_runs.drive import SharedDrive
from long_runs.job_record import JobRecord
from long_runs.lab import Seal
from long_runs.report import Report


class Cleaner(step_6.Cleaner):
    def __init__(self, drive: SharedDrive, settings: Settings, record: JobRecord) -> None:
        super().__init__(drive, settings)
        self._resume = record.session_id
        self._session_id = self._resume or str(uuid4())
        if self._resume is None:
            record.set_session_id(self._session_id)

    def options(self) -> ClaudeAgentOptions:
        if self._resume is None:
            return replace(super().options(), session_id=self._session_id)
        return replace(super().options(), resume=self._resume)

    async def run(self, request: str, seal: Seal) -> Report:
        return await super().run(request if self._resume is None else "Go on with the job.", seal)

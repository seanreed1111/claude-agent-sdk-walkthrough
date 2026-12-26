"""The data the nightly audit hands back."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    outdated: list[str]


REPORT_SCHEMA: dict[str, Any] = AuditReport.model_json_schema()

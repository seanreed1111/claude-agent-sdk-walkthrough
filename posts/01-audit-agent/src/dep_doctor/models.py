"""Pydantic models at both edges of the agent: tool inputs and the final report."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# PyPI's own rule for project names (PEP 508), kept short to stop prompt-sized input.
PACKAGE_NAME_PATTERN = r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$"

Severity = Literal["none", "low", "medium", "high", "critical"]


class PackageQuery(BaseModel):
    """Input of the pypi_latest_version tool."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=PACKAGE_NAME_PATTERN, max_length=100, description="PyPI package name")


class DependencyFinding(BaseModel):
    """What the agent found about one pinned dependency."""

    name: str = Field(description="Package name as written in pyproject.toml")
    pinned: str = Field(description="The pinned version, for example 2.25.0")
    latest: str | None = Field(description="Latest version on PyPI, or null if unknown")
    advisories: list[str] = Field(description="Advisory ids affecting the pinned version")
    severity: Severity = Field(description="Worst known severity for the pinned version")
    recommendation: str = Field(description="One concrete next step")


class AuditReport(BaseModel):
    """The agent's final answer, produced through structured output."""

    project: str = Field(description="Project name from pyproject.toml")
    summary: str = Field(description="Two sentences on the overall state")
    findings: list[DependencyFinding]

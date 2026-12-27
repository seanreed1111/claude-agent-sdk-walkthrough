"""Every piece of data that crosses a line: requests, replies, stream events, tool inputs."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# User and project names become folder names. No dots and no slashes, so a name can't walk
# out of its folder, and lower case only, because some disks treat Bob and bob as one.
Name = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
type UserId = Name
type ProjectName = Name

# PyPI's own rule for project names (PEP 508), kept short to stop prompt-sized input.
PACKAGE_NAME_PATTERN = r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$"


class Contract(BaseModel):
    """No unknown fields, and no changes afterwards."""

    model_config = ConfigDict(extra="forbid", frozen=True)


# --- What a client sends and gets back


class NewConversation(Contract):
    project: ProjectName = Field(description="One of your own projects")


class Conversation(Contract):
    id: UUID
    project: ProjectName


class Question(Contract):
    text: str = Field(min_length=1, max_length=4000)


class Answered(Contract):
    """The agent finished."""

    kind: Literal["answered"] = "answered"
    text: str
    cost_usd: float
    is_saved: bool = Field(
        description="False when the transcript couldn't be stored: "
        "the next message won't know about this one"
    )


type EndReason = Literal["turn_limit", "budget", "timed_out", "api_error", "stopped", "crashed"]


class Ended(Contract):
    """The run is over and there is no answer."""

    kind: Literal["ended"] = "ended"
    reason: EndReason
    cost_usd: float | None = Field(description="Null when the run ended without telling")


# --- What a client sees while it waits


class Text(Contract):
    """The next piece of the agent's text."""

    kind: Literal["text"] = "text"
    text: str


class Step(Contract):
    """The agent is using a tool."""

    kind: Literal["step"] = "step"
    tool: str


type Final = Answered | Ended
type Event = Annotated[Text | Step | Answered | Ended, Field(discriminator="kind")]


# --- Saying no

type RefusalKind = Literal["not_found", "busy", "user_busy", "daily_limit", "server_full"]


class Refusal(Contract):
    """Why a message wasn't even started."""

    kind: RefusalKind
    detail: str


class Refused(Exception):
    """Raised before any work starts. ``api.py`` turns it into a status code."""

    def __init__(self, kind: RefusalKind, detail: str) -> None:
        super().__init__(detail)
        self.refusal = Refusal(kind=kind, detail=detail)


# --- Tool inputs


class PackageQuery(Contract):
    """Input of the pypi_latest_version tool."""

    name: str = Field(pattern=PACKAGE_NAME_PATTERN, max_length=100, description="PyPI package name")


class PinQuery(Contract):
    """Input of the query_vulnerabilities tool."""

    package: str = Field(pattern=PACKAGE_NAME_PATTERN, max_length=100)
    version: str = Field(pattern=r"^[A-Za-z0-9.+!_-]+$", max_length=64)

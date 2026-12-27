"""What a run is made of: one small model per kind of event.

An event is written once and never changed. ``seq`` is the order in which this program saw
things. Calls that run side by side can finish in any order, so compare them by ``call_id``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

Json = Any
Purpose = Literal["live", "replay", "fork"]


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    seq: int = 0
    at: datetime
    agent: str | None = Field(default=None, description="None is the main agent")


class RunStarted(Event):
    kind: Literal["run.started"] = "run.started"
    run_id: str = Field(description="32 hex digits, also usable as an OpenTelemetry trace id")
    purpose: Purpose
    parent_run_id: str | None
    job: dict[str, Json] = Field(description="Everything the program needs to start this again")
    folder: str = Field(description="Where the agent worked")
    files: dict[str, str] = Field(description="Each file at the start, as a blob")
    version: str
    software: dict[str, str]


class ToolRequested(Event):
    """The model asked for a call. Nothing has happened yet."""

    kind: Literal["tool.requested"] = "tool.requested"
    call_id: str
    tool: str
    input: dict[str, Json]
    version: str | None
    is_done: bool | None = Field(description="Was everything already done before this call?")


class ToolRefused(Event):
    """One of our hooks said no."""

    kind: Literal["tool.refused"] = "tool.refused"
    call_id: str
    tool: str
    reason: str
    ends_run: bool = False


class ToolRejected(Event):
    """The CLI said no by itself: an unknown tool or invalid input. No hook hears of these."""

    kind: Literal["tool.rejected"] = "tool.rejected"
    call_id: str
    tool: str
    reason: str


class ToolFinished(Event):
    kind: Literal["tool.finished"] = "tool.finished"
    call_id: str
    tool: str
    output: str = Field(description="A blob")
    version: str | None
    files: str | None = Field(
        default=None, description="A blob with the name and blob of each file, if any changed"
    )
    milliseconds: int | None


class ToolFailed(Event):
    kind: Literal["tool.failed"] = "tool.failed"
    call_id: str
    tool: str
    error: str
    version: str | None


class AgentStarted(Event):
    kind: Literal["agent.started"] = "agent.started"
    name: str


class AgentStopped(Event):
    kind: Literal["agent.stopped"] = "agent.stopped"
    name: str
    last_message: str


class Checkpoint(Event):
    """A point the SDK can take the conversation back to: right after these results."""

    kind: Literal["checkpoint"] = "checkpoint"
    session_id: str
    message_id: str
    after: tuple[str, ...] = Field(description="The calls whose results it includes")


class StopRefused(Event):
    """The agent wanted to end, and a Stop hook sent it back."""

    kind: Literal["stop.refused"] = "stop.refused"
    reason: str


class Thinking(Event):
    """The raw request files blank this text out, so it is kept here."""

    kind: Literal["thinking"] = "thinking"
    signature: str
    text: str


class Fact(Event):
    """Something the program knows and no model had to say."""

    kind: Literal["fact"] = "fact"
    name: str
    data: dict[str, Json]


class Finding(Event):
    """A rule recognised a known failure."""

    kind: Literal["finding"] = "finding"
    code: str
    mast: str | None = Field(description="Its number in the MAST taxonomy, if it has one")
    message: str
    evidence: tuple[int, ...] = Field(description="The seq of each event this rests on")


class RunEnded(Event):
    kind: Literal["run.ended"] = "run.ended"
    subtype: str = Field(description="As the SDK reports it, or the exception that ended the run")
    is_error: bool
    api_status: int | None
    session_id: str | None
    cost_usd: float | None
    report: dict[str, Json] | None
    is_delivered: bool
    open_items: list[str] | None
    version: str | None


AnyEvent = Annotated[
    RunStarted
    | ToolRequested
    | ToolRefused
    | ToolRejected
    | ToolFinished
    | ToolFailed
    | AgentStarted
    | AgentStopped
    | Checkpoint
    | StopRefused
    | Thinking
    | Fact
    | Finding
    | RunEnded,
    Field(discriminator="kind"),
]
EVENT: TypeAdapter[AnyEvent] = TypeAdapter(AnyEvent)


class ModelCall(BaseModel):
    """One answered request to the model."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    conversation: int = Field(description="0 is the main agent, then each subagent as it starts")
    position: int
    at: datetime
    parts: dict[str, str] = Field(description="A fingerprint for each part of the request")
    request: str = Field(description="A blob")
    response: str = Field(description="A blob")
    message_id: str | None
    failed_attempts: int
    has_all_thinking: bool

"""The data contracts: every message that passes between the supervisor and a specialist.

A model here enforces nothing by existing. ``handoffs.py`` (subagents), ``team.py`` (one run
per specialist) and ``review.py`` (the final answer) are where data is checked against it.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

PackageName = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$", max_length=100)
]
VersionText = Annotated[str, Field(pattern=r"^[0-9][0-9A-Za-z.+!-]*$", max_length=40)]
ShortText = Annotated[str, Field(min_length=1, max_length=300)]
Severity = Literal["none", "low", "medium", "high", "critical"]
Role = Literal["security", "changes", "usage"]


class Contract(BaseModel):
    """Strict on purpose: no unknown fields, and "8" is not a number."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


# --- What goes in -----------------------------------------------------------------------


class Assignment(Contract):
    """All the supervisor writes. The program knows the rest and fills it in."""

    package: PackageName
    focus: ShortText | None = Field(
        default=None, description="Anything the specialist should look at first. Optional."
    )


class Upgrade(Contract):
    """One pin that is behind, and the release it could move to."""

    package: PackageName
    pinned: VersionText
    target: VersionText


class BreakingChange(Contract):
    """One change that can break code written for the pinned version."""

    name: ShortText = Field(description="The function, class, argument or behavior that changed")
    in_version: VersionText = Field(description="The release that changed it")
    instead: ShortText | None = Field(description="What replaces it, or null if nothing does")


class SecurityTask(Upgrade):
    focus: ShortText | None


class ChangesTask(Upgrade):
    focus: ShortText | None


class UsageTask(Contract):
    """Its input is another specialist's output."""

    package: PackageName
    breaking: list[BreakingChange] = Field(min_length=1, max_length=40)
    focus: ShortText | None


Task = SecurityTask | ChangesTask | UsageTask


# --- What comes back when it worked -----------------------------------------------------


class Done(Contract):
    """What every report has in common."""

    status: Literal["done"]
    package: PackageName


class Advisory(Contract):
    """One published vulnerability in the pinned version."""

    id: str = Field(pattern=r"^(GHSA|CVE|PYSEC)-[0-9A-Za-z-]+$", max_length=40)
    fixed_in: list[VersionText] = Field(description="Releases that fix it")
    matters_when: ShortText = Field(description="What a project must do to be exposed")


class SecurityReport(Done):
    severity: Severity = Field(description="Worst severity across the advisories")
    advisories: list[Advisory]

    @model_validator(mode="after")
    def _severity_matches_advisories(self) -> SecurityReport:
        if (self.severity == "none") != (not self.advisories):
            raise ValueError("severity is 'none' exactly when there are no advisories")
        return self


class ChangesReport(Done):
    breaking: list[BreakingChange] = Field(max_length=40)


class Use(Contract):
    """One line of the project that a breaking change affects."""

    change: ShortText = Field(description="The name of the breaking change, as in the task")
    file: str = Field(max_length=300, description="Path relative to the project folder")
    line: int = Field(ge=1)
    code: str = Field(min_length=1, max_length=1000, description="That line, copied exactly")


class UsageReport(Done):
    files_read: list[str] = Field(min_length=1, description="Every file you read for this task")
    uses: list[Use]


Report = SecurityReport | ChangesReport | UsageReport


# --- What comes back when it didn't -----------------------------------------------------

NextStep = Literal["retry", "reword", "give_up"]


class Failed(Contract):
    """A failure the specialist noticed and reported itself."""

    status: Literal["failed"]
    kind: Literal["source_unavailable", "source_not_found", "source_too_large", "task_unclear"]
    detail: ShortText = Field(description="What you tried and what happened")
    finished: list[ShortText] = Field(
        max_length=5, description="What you had established before it failed. Can be empty."
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def next_step(self) -> NextStep:
        match self.kind:
            case "source_unavailable":
                return "retry"
            case "task_unclear":
                return "reword"
            case _:
                return "give_up"


class Lost(Contract):
    """A failure the specialist could not report. Only the program creates one."""

    status: Literal["lost"] = "lost"
    kind: Literal[
        "turn_limit",
        "budget",
        "timed_out",
        "api_error",
        "crashed",
        "invalid_report",
        "no_report",
        "cut_off",
    ]
    detail: ShortText

    @computed_field  # type: ignore[prop-decorator]
    @property
    def next_step(self) -> NextStep:
        return "retry" if self.kind in ("timed_out", "api_error", "crashed") else "give_up"


Outcome = Report | Failed | Lost


# --- The envelopes: what a specialist may hand in ---------------------------------------


class Filing[R: Done](Contract):
    """A report or a failure, and nothing else. ``status`` says which."""

    outcome: Annotated[R | Failed, Field(discriminator="status")]


class NumberedFiling[R: Done](Filing[R]):
    """The same for a subagent, which has to say which task it is answering."""

    task_id: str = Field(description="The task_id from your task, copied exactly")


FILINGS: dict[Role, type[Filing[Any]]] = {
    "security": Filing[SecurityReport],
    "changes": Filing[ChangesReport],
    "usage": Filing[UsageReport],
}
NUMBERED_FILINGS: dict[Role, type[NumberedFiling[Any]]] = {
    "security": NumberedFiling[SecurityReport],
    "changes": NumberedFiling[ChangesReport],
    "usage": NumberedFiling[UsageReport],
}


# --- The supervisor's own answer --------------------------------------------------------

Action = Literal["upgrade", "change_code_first", "hold"]


class Decision(Contract):
    """What to do about one package."""

    package: PackageName
    action: Action
    severity: Severity | Literal["unknown"] = Field(
        description="From the security report, or 'unknown' if there is none"
    )
    because: ShortText


class Review(Contract):
    """The final answer: one decision for every package under review."""

    decisions: list[Decision]


def json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON schema, in the form the SDK accepts.

    Pydantic marks a tagged union with OpenAPI's ``discriminator`` keyword. The CLI checks an
    ``output_format`` schema strictly and refuses to start on a keyword it doesn't know.
    """

    def clean(node: Any) -> Any:
        if isinstance(node, dict):
            return {key: clean(value) for key, value in node.items() if key != "discriminator"}
        if isinstance(node, list):
            return [clean(item) for item in node]
        return node

    schema: dict[str, Any] = clean(model.model_json_schema())
    return schema

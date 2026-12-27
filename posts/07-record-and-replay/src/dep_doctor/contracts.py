"""The data that crosses a line between the program and a model, and helpers to check it."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

PackageName = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$", max_length=100)
]
VersionText = Annotated[str, Field(pattern=r"^[0-9][0-9A-Za-z.+!-]*$", max_length=40)]
ShortText = Annotated[str, Field(min_length=1, max_length=400)]


class Contract(BaseModel):
    """Strict on purpose: no unknown fields, and "8" is not a number."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


# --- The request --------------------------------------------------------------------------


class Goal(Contract):
    """One pin and the version it should end up at."""

    package: PackageName
    version: VersionText


class Brief(Contract):
    """What was asked, as data. Everything it doesn't mention stays as it is."""

    goals: tuple[Goal, ...] = Field(min_length=1)
    may_edit_code: bool | None = Field(
        default=None, description="None means that nobody has decided yet."
    )


# --- The agent's final answer ---------------------------------------------------------------


class Finished(Contract):
    """The agent says the job is done. The program checks that."""

    status: Literal["finished"]
    note: ShortText = Field(description="What a colleague should know about this change")


class Blocked(Contract):
    """The agent can't finish, and says why. A closed list, so a program can act on it."""

    status: Literal["blocked"]
    because: Literal["decision_needed", "tests_fail", "review_rejected", "cannot_do_it"]
    note: ShortText = Field(description="What you tried and what stopped you")


class Report(Contract):
    """An object around the choice, because a schema can't start with one."""

    outcome: Annotated[Finished | Blocked, Field(discriminator="status")]


# --- The reviewer's verdict ------------------------------------------------------------------


class Verdict(Contract):
    approved: bool
    objection: ShortText | None = Field(
        description="What is wrong and where, or null if you approve"
    )

    @model_validator(mode="after")
    def objection_exactly_when_rejected(self) -> Self:
        if self.approved == (self.objection is not None):
            raise ValueError("give an objection when you reject, and null when you approve")
        return self


# --- Helpers ----------------------------------------------------------------------------------


def explain(error: ValidationError) -> str:
    """Pydantic's own words, one problem per line, without echoing the input back."""
    return "\n".join(
        f"{'.'.join(str(part) for part in item['loc']) or 'answer'}: {item['msg']}"
        for item in error.errors(include_url=False, include_input=False)[:5]
    )


def json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON schema without ``discriminator``, a keyword the CLI refuses."""

    def clean(node: Any) -> Any:
        if isinstance(node, dict):
            return {key: clean(value) for key, value in node.items() if key != "discriminator"}
        if isinstance(node, list):
            return [clean(item) for item in node]
        return node

    schema: dict[str, Any] = clean(model.model_json_schema())
    return schema

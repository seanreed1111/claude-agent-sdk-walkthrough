from __future__ import annotations

import json
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from dep_doctor.contracts import (
    FILINGS,
    NUMBERED_FILINGS,
    Assignment,
    Failed,
    Lost,
    Review,
    SecurityReport,
    json_schema,
)
from tests.scripts import CHANGES, SECURITY, USAGE, failed

MODELS = [Assignment, Review, *FILINGS.values(), *NUMBERED_FILINGS.values()]


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_every_schema_is_one_the_sdk_accepts(model: Any) -> None:
    schema = json_schema(model)
    assert schema["type"] == "object"  # the API refuses a union at the top level
    assert not {"oneOf", "anyOf", "allOf"} & schema.keys()
    assert '"discriminator"' not in json.dumps(schema)  # the CLI refuses this keyword
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize(
    ("role", "report"), [("security", SECURITY), ("changes", CHANGES), ("usage", USAGE)]
)
def test_a_filing_takes_its_own_report_or_a_failure(role: Any, report: dict[str, Any]) -> None:
    envelope = FILINGS[role]
    assert envelope.model_validate({"outcome": report}).outcome.status == "done"
    assert envelope.model_validate({"outcome": failed("source_not_found")}).outcome.status
    other = CHANGES if role != "changes" else SECURITY
    with pytest.raises(ValidationError):
        envelope.model_validate({"outcome": other})


def test_a_specialist_cannot_claim_it_was_lost() -> None:
    lost = {"status": "lost", "kind": "budget", "detail": "x"}
    with pytest.raises(ValidationError, match="does not match any of the expected tags"):
        FILINGS["security"].model_validate({"outcome": lost})


def test_the_next_step_follows_from_the_kind_and_cannot_be_claimed() -> None:
    steps = {
        kind: Failed.model_validate(failed(kind)).next_step
        for kind in get_args(Failed.model_fields["kind"].annotation)
    }
    assert steps == {
        "source_unavailable": "retry",
        "source_not_found": "give_up",
        "source_too_large": "give_up",
        "task_unclear": "reword",
    }
    with pytest.raises(ValidationError, match="Extra inputs"):
        Failed.model_validate(failed("source_not_found") | {"next_step": "retry"})
    dumped = json.loads(Lost(kind="api_error", detail="x").model_dump_json())
    assert dumped["next_step"] == "retry"


def test_severity_and_advisories_have_to_agree() -> None:
    with pytest.raises(ValidationError, match="exactly when there are no advisories"):
        SecurityReport.model_validate(SECURITY | {"severity": "none"})
    with pytest.raises(ValidationError, match="exactly when there are no advisories"):
        SecurityReport.model_validate(SECURITY | {"advisories": []})


@pytest.mark.parametrize("name", ["../x", "a b", "", "@.env", "x" * 101])
def test_package_names_are_only_names(name: str) -> None:
    with pytest.raises(ValidationError):
        Assignment(package=name)

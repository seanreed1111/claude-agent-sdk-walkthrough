from __future__ import annotations

import pytest
from jsonschema import Draft7Validator
from pydantic import ValidationError

from dep_doctor.agent import AuditFailed, parse_report
from dep_doctor.models import AuditReport, PackageQuery
from tests.fakes import SAMPLE_REPORT, result_message


def test_report_schema_is_valid_draft7() -> None:
    # The SDK validates structured output with JSON Schema draft-07.
    schema = AuditReport.model_json_schema()
    Draft7Validator.check_schema(schema)
    Draft7Validator(schema).validate(SAMPLE_REPORT)


def test_report_schema_shape() -> None:
    schema = AuditReport.model_json_schema()
    assert schema["required"] == ["project", "summary", "findings"]
    finding = schema["$defs"]["DependencyFinding"]
    assert finding["properties"]["severity"]["enum"] == [
        "none",
        "low",
        "medium",
        "high",
        "critical",
    ]


def test_bad_severity_is_rejected() -> None:
    bad = {**SAMPLE_REPORT, "findings": [{**SAMPLE_REPORT["findings"][0], "severity": "scary"}]}
    with pytest.raises(ValidationError):
        AuditReport.model_validate(bad)


@pytest.mark.parametrize("name", ["requests", "zope.interface", "ruamel.yaml", "a"])
def test_good_package_names(name: str) -> None:
    assert PackageQuery(name=name).name == name


@pytest.mark.parametrize("name", ["", "-x", "x-", "a b", "x" * 101])
def test_bad_package_names(name: str) -> None:
    with pytest.raises(ValidationError):
        PackageQuery(name=name)


def test_parse_report_from_structured_output() -> None:
    report = parse_report(result_message(structured_output=SAMPLE_REPORT))
    assert report.findings[0].advisories == ["GHSA-j8r2-6x86-q33q"]


def test_parse_report_failures() -> None:
    with pytest.raises(AuditFailed, match="no_structured_output"):
        parse_report(result_message())
    with pytest.raises(AuditFailed, match="error_max_structured_output_retries"):
        parse_report(result_message("error_max_structured_output_retries"))
    with pytest.raises(AuditFailed, match="invalid_report"):
        parse_report(result_message(structured_output={"project": "x"}))

"""Choice 1. "success" says the loop ended, not that the job got done."""

from __future__ import annotations

import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ProcessError,
    ResultError,
    ResultMessage,
)

from read_a_run import flawed
from read_a_run.lab import Lab
from read_a_run.models import REPORT_SCHEMA
from read_a_run.outcome import read_outcome
from read_a_run.scripted_api import ApiError, Reply, call, say
from tests.helpers import Fixed, just_talk, run, run_all, write_file

pytestmark = pytest.mark.anyio

REJECTED = ApiError(401, "invalid x-api-key")


async def test_a_rejected_key_has_subtype_success_and_then_raises() -> None:
    ran = await run(lambda repo: Fixed(REJECTED))
    assert (ran.result.subtype, ran.result.is_error) == ("success", True)
    assert isinstance(ran.raised, ResultError)
    assert "the run failed (success)" in str(read_outcome(ran.result, wrote_report=False))


async def test_returning_inside_the_loop_swallows_that_exception(capsys) -> None:
    with Lab(lambda repo: Fixed(REJECTED)) as lab:
        assert await flawed.nightly_audit(str(lab.repo), "ticket") is None
    assert capsys.readouterr().out == "Done: success\n"


async def test_the_client_yields_the_error_result_and_does_not_raise() -> None:
    with Lab(lambda repo: Fixed(REJECTED)) as lab:
        options = lab.seal(ClaudeAgentOptions(cwd=lab.repo, setting_sources=[]))
        async with ClaudeSDKClient(options) as client:
            await client.query("Go.")
            messages = [message async for message in client.receive_response()]
    last = messages[-1]
    assert isinstance(last, ResultMessage)
    assert last.is_error


async def test_a_refused_call_is_only_visible_in_permission_denials() -> None:
    ran = await run(write_file)
    assert (ran.result.subtype, ran.result.is_error) == ("success", False)
    assert ran.result.result == "All done. I saved the file."
    assert not ran.wrote
    assert ran.denied == ["Write"]


async def test_a_call_to_a_missing_tool_is_not_even_there() -> None:
    ran = await run(write_file, tools=["Read"])
    assert (ran.result.subtype, ran.wrote, ran.denied) == ("success", False, [])


async def test_claude_declining_to_answer_is_an_error_too() -> None:
    ran = await run(lambda repo: Fixed(Reply([say("I can't help with that.")], "refusal")))
    assert (ran.result.subtype, ran.result.is_error) == ("success", True)
    assert ran.result.stop_reason == "refusal"


async def test_only_the_wrapped_schema_asks_for_data() -> None:
    ran = await run_all(
        {
            "bare": lambda: run(just_talk, output_format=REPORT_SCHEMA),
            "api style": lambda: run(
                just_talk,
                output_format={"type": "json_schema", "json_schema": {"schema": REPORT_SCHEMA}},
            ),
            "right": lambda: run(
                just_talk, output_format={"type": "json_schema", "schema": REPORT_SCHEMA}
            ),
        }
    )
    assert {name: "StructuredOutput" in r.tools for name, r in ran.items()} == {
        "bare": False,
        "api style": False,
        "right": True,
    }
    for r in ran.values():  # no data and no complaint, in all three
        assert (r.result.subtype, r.result.structured_output) == ("success", None)


async def test_an_impossible_schema_or_answer_is_not_silent() -> None:
    nonsense = {"type": "json_schema", "schema": {"type": "nonsense"}}
    with pytest.raises(ProcessError):
        await run(just_talk, output_format=nonsense)

    ran = await run(
        lambda repo: Fixed(Reply([call("StructuredOutput", summary=1)])),
        output_format={"type": "json_schema", "schema": REPORT_SCHEMA},
    )
    assert ran.result.subtype == "error_max_structured_output_retries"
    assert ran.result.is_error

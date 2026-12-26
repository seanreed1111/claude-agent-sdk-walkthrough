"""What the SDK and its CLI do by themselves: the reasons behind this folder's design.

Each test is a claim in the post. If a new SDK version changes one, a test here fails.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import pytest
from claude_agent_sdk import (
    AgentDefinition,
    ClaudeAgentOptions,
    HookMatcher,
    Message,
    ProcessError,
    ResultError,
    ResultMessage,
    create_sdk_mcp_server,
    query,
    tool,
)

from dep_doctor.contracts import NUMBERED_FILINGS, json_schema
from tests.fakes import FAKE_KEY, tool_results
from tests.scripted_api import Block, ScriptedApi, call, say

pytestmark = pytest.mark.anyio
FOREGROUND = {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}
ANSWER = {
    "type": "object",
    "properties": {"n": {"type": "integer"}},
    "required": ["n"],
    "additionalProperties": False,
}
Script = list[list[Block]]


class Model:
    """Plays a supervisor and one helper. The last turn of a script repeats."""

    def __init__(self, supervisor: Script, helper: Script | None = None, status: int = 200) -> None:
        self.scripts = {"supervisor": list(supervisor), "helper": list(helper or [[say("x")]])}
        self.requests: dict[str, list[dict[str, Any]]] = {"supervisor": [], "helper": []}
        self.times: list[float] = []
        self.status = status

    def __call__(self, body: dict[str, Any]) -> list[Block] | int:
        self.times.append(time.monotonic())
        who = "helper" if "HELPER" in json.dumps(body.get("system")) else "supervisor"
        self.requests[who].append(body)
        if self.status != 200:
            return self.status
        script = self.scripts[who]
        return script.pop(0) if len(script) > 1 else script[0]


@pytest.fixture
def lab(tmp_path: Path) -> Callable[..., Any]:
    async def run(
        model: Model, *, seconds: float = 20, env: dict[str, str] | None = None, **options: Any
    ) -> tuple[list[Message], Exception | None]:
        messages: list[Message] = []
        error: Exception | None = None
        with ScriptedApi(model) as api, anyio.move_on_after(seconds):
            all_options = ClaudeAgentOptions(
                system_prompt="SUPERVISOR",
                setting_sources=[],
                cwd=tmp_path,
                env={
                    "ANTHROPIC_API_KEY": FAKE_KEY.get_secret_value(),
                    "ANTHROPIC_BASE_URL": api.url,
                    "CLAUDE_CONFIG_DIR": str(tmp_path / "config"),
                    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                    "CLAUDE_CODE_MAX_RETRIES": "0",
                    **(env or {}),
                },
                **options,
            )
            try:
                async for message in query(prompt="go", options=all_options):
                    messages.append(message)
            except (ResultError, ProcessError) as exc:
                error = exc
        return messages, error

    return run


def helper(**changes: Any) -> dict[str, AgentDefinition]:
    return {"helper": AgentDefinition(description="helps", prompt="HELPER", **changes)}


def ask_helper(prompt: str = "look") -> Block:
    return call("Agent", description="x", subagent_type="helper", prompt=prompt)


def results(messages: list[Message]) -> list[ResultMessage]:
    return [message for message in messages if isinstance(message, ResultMessage)]


READ = [call("Read", file_path="notes.txt")]


# --- step 1: what crosses the line ----------------------------------------------------------


async def test_output_format_does_not_reach_the_subagent(lab) -> None:
    model = Model(
        [[ask_helper()], [call("StructuredOutput", n=1)]], [[say("Looks fine, 2 problems.")]]
    )
    output = {"type": "json_schema", "schema": ANSWER}
    await lab(model, env=FOREGROUND, tools=["Agent"], agents=helper(), output_format=output)
    offered = {who: {t["name"] for t in r[0]["tools"]} for who, r in model.requests.items()}
    assert "StructuredOutput" in offered["supervisor"]
    assert "StructuredOutput" not in offered["helper"]


async def test_a_report_arrives_as_wrapped_text(lab) -> None:
    model = Model([[ask_helper()], [say("done")]], [[say('{"n": 1}')]])
    await lab(model, env=FOREGROUND, tools=["Agent"], agents=helper())
    text = tool_results(model.requests["supervisor"][1])[0]
    assert '{"n": 1}' in text and "[Subagent hand-back]" in text and "agentId:" in text


@pytest.mark.parametrize("background", [None, False])
async def test_the_first_result_comes_before_the_report(lab, background) -> None:
    model = Model([[ask_helper()], [say("started it")], [say("it found 42")]], [[say("42")]])
    messages, _ = await lab(model, tools=["Agent"], agents=helper(background=background))
    assert results(messages)[0].result == "started it"
    assert results(messages)[-1].result == "it found 42"


async def test_the_env_setting_waits_and_gives_one_result(lab) -> None:
    model = Model([[ask_helper()], [say("it found 42")]], [[say("42")]])
    messages, _ = await lab(model, env=FOREGROUND, tools=["Agent"], agents=helper())
    assert [result.result for result in results(messages)] == ["it found 42"]


async def test_built_in_agents_are_on_offer_unless_turned_off(lab) -> None:
    off = {"CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS": "1"}
    for env, offered in (({}, True), (off, False)):
        model = Model([[say("hi")]])
        await lab(model, env=env, tools=["Agent"], agents=helper())
        assert ("- general-purpose:" in json.dumps(model.requests["supervisor"][0])) is offered


async def test_at_paths_in_a_subagents_prompt_stay_text(lab, tmp_path) -> None:
    (tmp_path / "notes.txt").write_text("PRIVATE")
    model = Model([[ask_helper("see @notes.txt")], [say("done")]])
    await lab(model, env=FOREGROUND, tools=["Agent"], agents=helper())
    assert "PRIVATE" not in json.dumps(model.requests)


# --- step 2: what a check can and can't hold ------------------------------------------------


async def test_a_subagent_stop_hook_is_overruled_after_eight_blocks(lab) -> None:
    async def never(data, tool_use_id, context):
        return {"decision": "block", "reason": "not valid"}

    model = Model([[ask_helper()], [say("done")]], [[say("prose")]])
    hooks = {"SubagentStop": [HookMatcher(hooks=[never])]}
    await lab(model, env=FOREGROUND, tools=["Agent"], agents=helper(), hooks=hooks)
    assert len(model.requests["helper"]) == 9
    assert "prose" in tool_results(model.requests["supervisor"][-1])[0]


async def test_a_subagent_stop_hook_does_not_run_at_the_turn_limit(lab) -> None:
    stops: list[str] = []

    async def watch(data, tool_use_id, context):
        stops.append(data["agent_type"])
        return {}

    model = Model([[ask_helper()], [say("done")]], [READ])
    hooks = {"SubagentStop": [HookMatcher(hooks=[watch])]}
    agents = helper(tools=["Read"], maxTurns=2)
    await lab(model, env=FOREGROUND, tools=["Agent", "Read"], agents=agents, hooks=hooks)
    assert stops == []
    assert "stopped at its 2-turn limit" in tool_results(model.requests["supervisor"][-1])[0]


async def test_the_sdks_own_message_for_a_union_misleads_and_skips_the_tool(lab) -> None:
    reached: list[Any] = []

    @tool("file", "x", json_schema(NUMBERED_FILINGS["security"]))
    async def file(args: dict[str, Any]) -> dict[str, Any]:
        reached.append(args)
        return {"content": []}

    incomplete = call("mcp__s__file", task_id="1", outcome={"status": "done", "package": "x"})
    model = Model([[incomplete], [say("done")]])
    servers = {"s": create_sdk_mcp_server("s", tools=[file])}
    await lab(model, tools=[], mcp_servers=servers, allowed_tools=["mcp__s__file"])
    message = tool_results(model.requests["supervisor"][1])[0]
    assert message == "Input validation error: 'failed' was expected"
    assert reached == []


async def test_the_cli_refuses_pydantics_discriminator_keyword(lab) -> None:
    schema = NUMBERED_FILINGS["security"].model_json_schema()
    model = Model([[say("x")]])
    messages, error = await lab(
        model, tools=[], output_format={"type": "json_schema", "schema": schema}
    )
    assert error is not None and not results(messages) and not model.requests["supervisor"]


# --- step 3: how the limits work together ---------------------------------------------------


async def test_failed_checks_use_up_turns(lab) -> None:
    @tool("t", "x", ANSWER)
    async def t(args: dict[str, Any]) -> dict[str, Any]:
        return {"content": []}

    model = Model([[call("mcp__s__t", n="one")]])
    servers = {"s": create_sdk_mcp_server("s", tools=[t])}
    messages, _ = await lab(
        model, tools=[], mcp_servers=servers, allowed_tools=["mcp__s__t"], max_turns=3
    )
    assert results(messages)[0].subtype == "error_max_turns"
    assert len(model.requests["supervisor"]) == 3


async def test_the_supervisors_max_turns_does_not_stop_a_subagent(lab) -> None:
    model = Model([[ask_helper()], [say("done")]], [*[READ] * 8, [say("report")]])
    agents = helper(tools=["Read"])
    messages, _ = await lab(
        model, env=FOREGROUND, tools=["Agent", "Read"], agents=agents, max_turns=2
    )
    assert len(model.requests["helper"]) == 9
    assert results(messages)[0].subtype == "success"


async def test_tries_for_the_final_answer_are_counted_in_total(lab) -> None:
    wrong = [call("StructuredOutput", n="one")]
    model = Model([wrong, READ, wrong, READ, wrong, wrong])
    env = {"MAX_STRUCTURED_OUTPUT_RETRIES": "3"}
    output = {"type": "json_schema", "schema": ANSWER}
    messages, _ = await lab(model, env=env, tools=["Read"], output_format=output)
    assert results(messages)[0].subtype == "error_max_structured_output_retries"
    assert len(model.requests["supervisor"]) == 5  # three wrong answers, two reads between


async def test_api_errors_are_retried_with_growing_pauses_and_cost_no_turn(lab) -> None:
    model = Model([[say("x")]], status=500)
    messages, _ = await lab(model, env={"CLAUDE_CODE_MAX_RETRIES": "3"}, tools=[])
    pauses = [b - a for a, b in zip(model.times, model.times[1:], strict=False)]
    assert len(pauses) == 3 and pauses[0] < pauses[1] < pauses[2]
    assert results(messages)[0].is_error and results(messages)[0].num_turns == 1


async def _nothing(data, tool_use_id, context):
    return {}


@pytest.mark.parametrize(
    "extra",
    [
        {"hooks": {"PreToolUse": [HookMatcher(hooks=[_nothing])]}},
        {"mcp_servers": {"s": create_sdk_mcp_server("s", tools=[])}},
    ],
    ids=["hook", "server"],
)
async def test_reading_on_after_a_budget_error_keeps_the_subagent_spending(lab, extra) -> None:
    model = Model([[ask_helper()], [say("done")]], [READ])
    messages, _ = await lab(
        model,
        seconds=4,
        env=FOREGROUND,
        tools=["Agent", "Read"],
        agents=helper(tools=["Read"]),
        max_budget_usd=0.001,
        **extra,
    )
    [result] = results(messages)
    assert result.subtype == "error_max_budget_usd"
    after = messages[messages.index(result) + 1 :]
    assert len(after) > 20  # the stream never ended: the test's own time limit cut it off

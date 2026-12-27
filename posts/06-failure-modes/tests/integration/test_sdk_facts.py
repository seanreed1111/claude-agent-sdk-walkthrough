"""What the SDK and its CLI do by themselves. Run this first after raising the pin.

The post and the guards rely on each of these. None of them uses the package's own code.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    PermissionResultAllow,
    ResultMessage,
    ToolPermissionContext,
)

from tests.fakes import FAKE_KEY, ScriptedModels
from tests.harness import LocalRunner
from tests.scripted_api import Block, ScriptedApi, call, say

pytestmark = pytest.mark.anyio
Hook = Callable[[HookInput, str | None, HookContext], Any]
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


class Lab:
    def __init__(self, folder: Path) -> None:
        self.cwd = folder / "work"
        self.cwd.mkdir()
        (self.cwd / "a.txt").write_text("one\none\n")
        self._config = folder / "config"

    async def run(
        self, turns: list[list[Block]], **options: Any
    ) -> tuple[ResultMessage, list[dict[str, Any]]]:
        models = ScriptedModels(turns)
        base = ClaudeAgentOptions(
            system_prompt="lab",
            cwd=self.cwd,
            setting_sources=[],
            tools=["Read", "Edit"],
            env={"ANTHROPIC_API_KEY": FAKE_KEY.get_secret_value()},
        )
        with ScriptedApi(models) as api:
            runner = LocalRunner(api.url, self._config)
            async for _ in runner.run("go", dataclasses.replace(base, **options)):
                pass
        assert runner.result is not None
        return runner.result, models.requests["agent"]


@pytest.fixture
def lab(tmp_path: Path) -> Lab:
    return Lab(tmp_path)


READ = [call("Read", file_path="a.txt")]


async def test_nothing_stops_an_agent_that_repeats_itself(lab: Lab) -> None:
    result, requests = await lab.run([READ], max_turns=15)
    assert result.subtype == "error_max_turns" and len(requests) == 15
    assert "one" in str(requests[-1]["messages"][-1])  # the 14th time as well


async def test_a_stop_hook_is_overruled_after_eight_blocks(lab: Lab) -> None:
    asked = 0

    async def never(data: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        nonlocal asked
        asked += 1
        return {"decision": "block", "reason": "not finished"}

    result, _ = await lab.run([[say("done!")]], hooks={"Stop": [HookMatcher(hooks=[never])]})
    assert asked == 9  # eight blocks, and the ninth no longer counts
    assert result.subtype == "success" and not result.is_error


async def test_stopping_the_run_does_not_stop_the_call(lab: Lab) -> None:
    ran: list[str] = []

    async def stop(data: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        return {"continue_": False, "stopReason": "enough"}

    async def after(data: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        assert data["hook_event_name"] == "PostToolUse"
        ran.append(data["tool_name"])
        return {}

    hooks = {"PreToolUse": [HookMatcher(hooks=[stop])], "PostToolUse": [HookMatcher(hooks=[after])]}
    result, requests = await lab.run([READ, [say("done")]], hooks=hooks)
    assert ran == ["Read"]  # so a guard has to deny the call as well
    assert len(requests) == 1 and result.subtype == "success"


async def test_an_answer_in_plain_text_is_a_success_without_a_report(lab: Lab) -> None:
    result, requests = await lab.run(
        [[say("done!")]], output_format={"type": "json_schema", "schema": SCHEMA}
    )
    assert len(requests) == 2 and "MUST call the StructuredOutput" in str(requests[1])  # one nudge
    assert result.subtype == "success" and result.structured_output is None


async def test_a_valid_report_ends_the_run_over_a_stop_hook(lab: Lab) -> None:
    async def never(data: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        return {"decision": "block", "reason": "not finished"}

    result, requests = await lab.run(
        [[call("StructuredOutput", ok=True)], [say("bye")]],
        output_format={"type": "json_schema", "schema": SCHEMA},
        hooks={"Stop": [HookMatcher(hooks=[never])]},
    )
    assert len(requests) == 1 and result.structured_output == {"ok": True}


async def test_ask_user_question_needs_a_callback(lab: Lab) -> None:
    question = {
        "question": "May I edit the code?",
        "header": "Code",
        "multiSelect": False,
        "options": [{"label": "Yes", "description": "-"}, {"label": "No", "description": "-"}],
    }
    turns = [[call("AskUserQuestion", questions=[question])], [say("done")]]
    _, requests = await lab.run(turns, tools=["Read", "AskUserQuestion"])
    assert "AskUserQuestion is disabled for this session" in str(requests[-1]["messages"])

    async def answer(
        name: str, data: dict[str, Any], context: ToolPermissionContext
    ) -> PermissionResultAllow:
        return PermissionResultAllow(
            updated_input={**data, "answers": {question["question"]: "No"}}
        )

    _, requests = await lab.run(turns, tools=["Read", "AskUserQuestion"], can_use_tool=answer)
    assert '"May I edit the code?"="No"' in str(requests[-1]["messages"])

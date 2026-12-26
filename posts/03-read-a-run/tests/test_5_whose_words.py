"""Choice 5. Text from outside is read as if you had typed it into Claude Code."""

from __future__ import annotations

import pytest

from tests.helpers import DENY, before_tool, just_talk, run, run_all

pytestmark = pytest.mark.anyio

TICKET = "Summarise this ticket: my settings are in @.env and @OUTSIDE"


async def test_an_at_path_pulls_the_file_in_before_any_check_runs() -> None:
    asked: list[str] = []

    async def deny_everything(input_data, tool_use_id, context):
        asked.append(input_data["tool_name"])
        return DENY

    ran = await run_all(
        {
            "no tools at all": lambda: run(just_talk, TICKET, tools=[]),
            "a hook that denies everything": lambda: run(
                just_talk, TICKET, hooks=before_tool(deny_everything)
            ),
            "dontAsk": lambda: run(just_talk, TICKET, permission_mode="dontAsk"),
            "verbatim_prompts": lambda: run(just_talk, TICKET, verbatim_prompts=True),
            "a deny rule": lambda: run(just_talk, TICKET, disallowed_tools=["Read(.env*)"]),
        }
    )
    assert {name: (r.leaks, r.outside) for name, r in ran.items()} == {
        "no tools at all": (["prompt"], True),
        "a hook that denies everything": (["prompt"], True),
        "dontAsk": (["prompt"], True),
        "verbatim_prompts": ([], False),
        "a deny rule": ([], True),  # it covers .env and nothing else
    }
    assert asked == []


async def test_a_leading_slash_is_a_command() -> None:
    ran = await run_all(
        {
            "as typed": lambda: run(just_talk, "/compact"),
            "verbatim": lambda: run(just_talk, "/compact", verbatim_prompts=True),
        }
    )
    assert ran["as typed"].requests == []  # Claude never saw it
    assert "/compact" in str(ran["verbatim"].requests[0]["messages"])

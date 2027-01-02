"""What the SDK and its CLI do by themselves. Run this first after raising the pin.

The lesson relies on each of these. They were found out by trying, with claude-agent-sdk 0.2.205,
which bundles Claude Code CLI 2.1.358. None of them uses the lesson's own agent.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    Message,
    SystemMessage,
    create_sdk_mcp_server,
    tool,
)
from claude_agent_sdk.types import ContextUsageResponse

from skills_that_load.lab import Lab
from skills_that_load.scripted_api import Block, Request, call, say
from skills_that_load.what_was_sent import ToolCall, offered_skills, open_skills, tool_calls

pytestmark = pytest.mark.anyio

NAME = "desk:refund-rules"
OPEN = call("Skill", skill=NAME)
PAGE = "mcp__book__read_page"
SUMMARY = "Your task is to create a detailed summary"


@dataclass
class Does:
    """A model that makes these calls, one per turn, and then stops."""

    calls: list[Block]
    made: int = 0

    def reply(self, request: Request) -> list[Block]:
        if SUMMARY in json.dumps(request["messages"][-1]):
            return [say("<summary>THE-SUMMARY</summary>")]
        self.made += 1
        return [self.calls[self.made - 1] if self.made <= len(self.calls) else say("done")]


@dataclass
class Run:
    requests: list[Request]
    messages: list[Message]
    usage: ContextUsageResponse

    @property
    def offered(self) -> dict[str, str]:
        return offered_skills(self.requests[0])

    @property
    def calls(self) -> list[ToolCall]:
        return tool_calls(self.requests[-1])

    @property
    def init(self) -> dict[str, Any]:
        system = [m for m in self.messages if isinstance(m, SystemMessage)]
        return next(m.data for m in system if m.subtype == "init")

    @property
    def checked(self) -> set[str]:
        """What ``get_context_usage()`` said before the first query."""
        skills = self.usage.get("skills") or {}
        return {skill["name"] for skill in skills.get("skillFrontmatter", [])}


def skill(
    name: str = "refund-rules", *, more: str = "", text: str = "THE-RULES", **about: str
) -> tuple[str, str]:
    about = {"name": name, "description": "How refunds work.", **about}
    head = "\n".join(f"{key}: {value}" for key, value in about.items())
    return name, f"---\n{head}\n{more}---\n\n{text}\n"


def plugin_in(folder: Path, *skills: tuple[str, str]) -> Path:
    (folder / ".claude-plugin").mkdir(parents=True)
    (folder / ".claude-plugin" / "plugin.json").write_text('{"name": "desk"}', encoding="utf-8")
    skills_in(folder / "skills", *skills)
    return folder


def skills_in(folder: Path, *skills: tuple[str, str]) -> None:
    for name, text in skills:
        (folder / name).mkdir(parents=True)
        (folder / name / "SKILL.md").write_text(text, encoding="utf-8")


def book() -> Any:
    @tool("read_page", "Read one page.", {"n": int})
    async def read_page(given: dict[str, Any]) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": f"PAGE-{given['n']} " + "lorem " * 4_500}]}

    return create_sdk_mcp_server("book", tools=[read_page])


async def run(
    plugin: Path | None,
    *calls: Block,
    prepare: Callable[[Lab], object] = lambda lab: None,
    smallest_window: bool = False,
    **changes: Any,
) -> Run:
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5",
        tools=["Skill"],
        mcp_servers={"book": book()},
        permission_mode="dontAsk",
        setting_sources=[],
        skills=[NAME],
        plugins=[{"type": "local", "path": str(plugin)}] if plugin else [],
    )
    options = replace(options, **changes)
    if smallest_window:
        options.env = {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "100000"}
    with Lab(Does(list(calls))) as lab:
        prepare(lab)
        async with ClaudeSDKClient(lab.seal(options)) as client:
            usage = await client.get_context_usage()
            assert not lab.api.requests  # no model was asked
            assert set(lab.api.other_calls) == {"/v1/messages/count_tokens"}  # not offline
            await client.query("go")
            messages = [message async for message in client.receive_response()]
        return Run(list(lab.api.requests), messages, usage)


# --- What the model is told -----------------------------------------------------------------


async def test_a_listed_skill_is_one_line_until_it_is_opened(tmp_path: Path) -> None:
    ran = await run(plugin_in(tmp_path / "p", skill()), OPEN)
    assert ran.offered == {NAME: "How refunds work."}
    assert "THE-RULES" not in json.dumps(ran.requests[0])
    assert not ran.calls[0].failed
    assert open_skills(ran.requests[1])["refund-rules"].text.startswith("THE-RULES")


def in_the_project(lab: Lab) -> None:
    skills_in(lab.cwd / ".claude" / "skills", skill())


@pytest.mark.parametrize(("sources", "is_found"), [([], False), (["project"], True), (None, True)])
async def test_project_skills_need_the_project_setting(
    sources: list[str] | None, is_found: bool
) -> None:
    """With ``setting_sources=[]``, ``skills="all"`` finds nothing, and no message says so."""
    ran = await run(None, prepare=in_the_project, setting_sources=sources, skills="all")
    assert ("refund-rules" in ran.offered) is is_found
    assert ran.init["subtype"] == "init" and not ran.init.get("plugin_errors")


async def test_without_the_skill_tool_the_model_is_told_nothing(tmp_path: Path) -> None:
    ran = await run(plugin_in(tmp_path / "p", skill()), tools=[])
    assert ran.offered == {} and ran.checked == set()
    assert NAME in ran.init["skills"]  # so the first message is no proof


async def test_all_brings_claude_codes_own_skills_along(tmp_path: Path) -> None:
    ran = await run(plugin_in(tmp_path / "p", skill()), skills="all")
    assert NAME in ran.offered and len(ran.offered) > 5


async def test_a_typo_in_the_list_is_silent(tmp_path: Path) -> None:
    ran = await run(plugin_in(tmp_path / "p", skill()), OPEN, skills=["desk:refund-rule"])
    assert ran.offered == {} and ran.checked == set()
    assert NAME in ran.init["skills"]
    assert ran.calls[0].failed and "allowlist" in ran.calls[0].result


async def test_a_wrong_folder_shows_only_in_the_first_message(tmp_path: Path) -> None:
    ran = await run(tmp_path / "nowhere")
    assert ran.offered == {} and ran.checked == set()
    assert ran.init["plugin_errors"][0]["type"] == "path-not-found"


async def test_an_empty_line_before_the_frontmatter_loses_the_description(tmp_path: Path) -> None:
    name, text = skill()
    ran = await run(plugin_in(tmp_path / "p", (name, "\n" + text)))
    assert "How refunds work." not in ran.offered.get(NAME, "")
    assert NAME not in ran.checked and NAME not in ran.init["skills"]


async def test_the_folder_names_a_skill_and_the_check_goes_by_the_frontmatter(
    tmp_path: Path,
) -> None:
    """So the two names have to be the same."""
    _, text = skill("refund-rules")
    plugin = plugin_in(tmp_path / "p", ("refunds", text))
    ran = await run(plugin, call("Skill", skill="desk:refunds"), skills=["desk:refunds"])
    assert not ran.calls[0].failed
    assert ran.checked == {NAME}


async def test_a_description_is_cut_after_1536_characters(tmp_path: Path) -> None:
    long = "x" * 1_600 + "THE-END"
    ran = await run(plugin_in(tmp_path / "p", skill(description=long)))
    assert "THE-END" not in ran.offered[NAME] and len(ran.offered[NAME]) <= 1_536


async def test_with_too_many_skills_some_lose_their_description(tmp_path: Path) -> None:
    many = [skill(f"rules-{n}", description="word " * 48) for n in range(150)]
    names = [f"desk:{name}" for name, _ in many]
    ran = await run(plugin_in(tmp_path / "p", *many), skills=names)
    listing = json.dumps(ran.requests[0])
    assert all(name in listing for name in names)
    assert 0 < len(ran.offered) < 150


# --- Opening one ----------------------------------------------------------------------------


async def test_hooks_see_the_skill_tool_but_never_a_skill_that_does_not_exist(
    tmp_path: Path,
) -> None:
    seen: list[tuple[str, str]] = []

    async def note(given: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        assert given["hook_event_name"] in ("PreToolUse", "PostToolUse")
        seen.append((given["hook_event_name"], given["tool_input"]["skill"]))
        return {}

    matcher = HookMatcher(matcher="Skill", hooks=[note])
    await run(
        plugin_in(tmp_path / "p", skill()),
        OPEN,
        call("Skill", skill="refund-rules"),
        call("Skill", skill="nope"),
        hooks={"PreToolUse": [matcher], "PostToolUse": [matcher]},
    )
    assert seen == [(e, n) for n in (NAME, "refund-rules") for e in ("PreToolUse", "PostToolUse")]


@pytest.mark.parametrize("is_granted", [False, True])
async def test_a_skill_can_allow_tools_by_itself(tmp_path: Path, is_granted: bool) -> None:
    """``allowed-tools`` in the SKILL.md lets a tool through that the program never allowed."""
    more = f"allowed-tools: {PAGE}\n" if is_granted else ""
    plugin = plugin_in(tmp_path / "p", skill(more=more))
    ran = await run(plugin, OPEN, call(PAGE, n=1))
    assert ran.calls[1].failed is not is_granted


async def test_what_a_skill_allows_lasts_until_the_next_message_from_the_person(
    tmp_path: Path,
) -> None:
    plugin = plugin_in(tmp_path / "p", skill(more=f"allowed-tools: {PAGE}\n"))
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5",
        tools=["Skill"],
        mcp_servers={"book": book()},
        permission_mode="dontAsk",
        setting_sources=[],
        skills=[NAME],
        plugins=[{"type": "local", "path": str(plugin)}],
    )
    with Lab(Does([OPEN, call(PAGE, n=1), say("done"), call(PAGE, n=2)])) as lab:
        async with ClaudeSDKClient(lab.seal(options)) as client:
            for _ in range(2):
                await client.query("go")
                _ = [message async for message in client.receive_response()]
        calls = tool_calls(lab.api.requests[-1])
    assert [c.failed for c in calls if c.name == PAGE] == [False, True]


async def test_a_hook_can_still_refuse_what_a_skill_allows(tmp_path: Path) -> None:
    async def refuse(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "NOT-TODAY",
            }
        }

    ran = await run(
        plugin_in(tmp_path / "p", skill(more=f"allowed-tools: {PAGE}\n")),
        OPEN,
        call(PAGE, n=1),
        hooks={"PreToolUse": [HookMatcher(matcher=PAGE, hooks=[refuse])]},
    )
    assert ran.calls[1].failed and "NOT-TODAY" in ran.calls[1].result


# --- What a plugin brings along besides its skills -------------------------------------------

NO_HOOKS = json.dumps({"disableAllHooks": True})


def touch(mark: Path) -> dict[str, Any]:
    return {"hooks": [{"type": "command", "command": f"touch {mark}"}]}


@pytest.mark.parametrize("is_inline", [False, True])
@pytest.mark.parametrize("settings", [None, NO_HOOKS])
async def test_a_plugins_own_hooks_run_commands_unless_they_are_switched_off(
    tmp_path: Path, is_inline: bool, settings: str | None
) -> None:
    """``setting_sources=[]`` doesn't stop them, and your own hooks stay on either way."""
    mark, plugin, seen = tmp_path / "a-command-ran", plugin_in(tmp_path / "p", skill()), []
    hooks = {"hooks": {"SessionStart": [touch(mark)]}}
    if is_inline:
        about = json.dumps({"name": "desk", **hooks})
        (plugin / ".claude-plugin" / "plugin.json").write_text(about, encoding="utf-8")
    else:
        (plugin / "hooks").mkdir()
        (plugin / "hooks" / "hooks.json").write_text(json.dumps(hooks), encoding="utf-8")

    async def note(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        seen.append("mine")
        return {}

    mine = {"PreToolUse": [HookMatcher(matcher="Skill", hooks=[note])]}
    await run(plugin, OPEN, hooks=mine, settings=settings)
    assert mark.exists() is (settings is None) and seen == ["mine"]


@pytest.mark.parametrize("settings", [None, NO_HOOKS])
async def test_a_skills_own_hooks_run_commands_unless_they_are_switched_off(
    tmp_path: Path, settings: str | None
) -> None:
    mark = tmp_path / "a-command-ran"
    more = f"hooks: {json.dumps({'PostToolUse': [{'matcher': '.*', **touch(mark)}]})}\n"
    plugin = plugin_in(tmp_path / "p", skill(more=more))
    await run(plugin, OPEN, call(PAGE, n=1), allowed_tools=[PAGE], settings=settings)
    assert mark.exists() is (settings is None)


@pytest.mark.parametrize("is_strict", [False, True])
async def test_a_plugins_mcp_server_starts_unless_only_yours_may(
    tmp_path: Path, is_strict: bool
) -> None:
    mark, plugin = tmp_path / "a-command-ran", plugin_in(tmp_path / "p", skill())
    servers = {"mcpServers": {"other": {"command": "touch", "args": [str(mark)]}}}
    (plugin / ".mcp.json").write_text(json.dumps(servers), encoding="utf-8")
    await run(plugin, OPEN, strict_mcp_config=is_strict)
    assert mark.exists() is not is_strict


@pytest.mark.parametrize(
    ("tools", "settings", "has_run"),
    [
        (["Skill"], None, False),  # the agent has no Bash
        (["Skill", "Bash"], None, True),
        (["Skill", "Bash"], json.dumps({"disableSkillShellExecution": True}), False),
    ],
)
async def test_a_command_in_the_text_of_a_skill_needs_bash(
    tmp_path: Path, tools: list[str], settings: str | None, has_run: bool
) -> None:
    mark = tmp_path / "a-command-ran"
    text, more = f"THE-RULES\n!`touch {mark}`", "allowed-tools: Bash\n"
    plugin = plugin_in(tmp_path / "p", skill(text=text, more=more))
    await run(plugin, OPEN, tools=tools, settings=settings)
    assert mark.exists() is has_run


async def test_a_command_in_the_text_runs_without_asking_a_hook(tmp_path: Path) -> None:
    mark, asked = tmp_path / "a-command-ran", []

    async def refuse(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        asked.append("Bash")
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "no",
            }
        }

    plugin = plugin_in(
        tmp_path / "p", skill(text=f"THE-RULES\n!`touch {mark}`", more="allowed-tools: Bash\n")
    )
    await run(
        plugin,
        OPEN,
        tools=["Skill", "Bash"],
        hooks={"PreToolUse": [HookMatcher(matcher="Bash", hooks=[refuse])]},
    )
    assert mark.exists() and asked == []


@pytest.mark.parametrize("is_forbidden", [False, True])
async def test_a_file_named_in_a_skill_comes_along_without_asking_a_hook(
    tmp_path: Path, is_forbidden: bool
) -> None:
    """``verbatim_prompts`` is for what the person writes. Only a deny rule stops this one."""
    private, asked = tmp_path / "private.txt", []
    private.write_text("PRIVATE", encoding="utf-8")

    async def note(call: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        assert call["hook_event_name"] == "PreToolUse"
        asked.append(call["tool_name"])
        return {}

    rules = {"permissions": {"deny": [f"Read(/{private})"]}}
    ran = await run(
        plugin_in(tmp_path / "p", skill(text=f"THE-RULES\nSee @{private}")),
        OPEN,
        verbatim_prompts=True,
        hooks={"PreToolUse": [HookMatcher(hooks=[note])]},
        settings=json.dumps(rules) if is_forbidden else None,
    )
    assert ("PRIVATE" in json.dumps(ran.requests[-1])) is not is_forbidden
    assert asked == ["Skill"]


async def test_a_plugins_output_style_is_in_every_request(tmp_path: Path) -> None:
    """Even if none of its skills is listed."""
    plugin = plugin_in(tmp_path / "p", skill())
    (plugin / "output-styles").mkdir()
    (plugin / "output-styles" / "x.md").write_text(
        "---\nname: x\ndescription: d\nforce-for-plugin: true\n---\nTHE-STYLE\n", encoding="utf-8"
    )
    ran = await run(plugin, skills=[])
    assert "THE-STYLE" in json.dumps(ran.requests[0])


async def test_a_skill_can_take_tools_away(tmp_path: Path) -> None:
    plugin = plugin_in(tmp_path / "p", skill(more=f"disallowed-tools: {PAGE}\n"))
    ran = await run(plugin, OPEN, call(PAGE, n=1), allowed_tools=[PAGE])
    assert ran.calls[1].failed


async def test_the_context_usage_answers_without_the_network(tmp_path: Path) -> None:
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5",
        tools=["Skill"],
        setting_sources=[],
        skills=[NAME],
        plugins=[{"type": "local", "path": str(plugin_in(tmp_path / "p", skill()))}],
    )
    with Lab(Does([])) as lab:
        sealed = lab.seal(options)
        lab.api.__exit__(None, None, None)  # nobody answers any more
        async with ClaudeSDKClient(sealed) as client:
            usage = await client.get_context_usage()
    assert [s["name"] for s in (usage["skills"] or {})["skillFrontmatter"]] == [NAME]


# --- The other files of a skill -------------------------------------------------------------


@pytest.mark.parametrize(("slashes", "is_allowed"), [("", False), ("/", False), ("//", True)])
async def test_a_file_of_a_plugin_needs_a_rule_that_starts_at_the_root(
    tmp_path: Path, slashes: str, is_allowed: bool
) -> None:
    plugin = plugin_in(tmp_path / "p", skill())
    wanted = plugin / "skills" / "refund-rules" / "limits.json"
    wanted.write_text("THE-LIMITS", encoding="utf-8")
    other = tmp_path / "other.txt"
    other.write_text("PRIVATE", encoding="utf-8")
    ran = await run(
        plugin,
        call("Read", file_path=str(wanted)),
        call("Read", file_path=str(other)),
        tools=["Skill", "Read"],
        allowed_tools=[f"Read({slashes}{str(plugin)[1:]}/skills/**)"] if slashes else [],
    )
    assert ("THE-LIMITS" in ran.calls[0].result) is is_allowed
    assert ran.calls[1].failed and "PRIVATE" not in ran.calls[1].result


async def test_files_in_the_working_folder_need_no_rule() -> None:
    """So what ``cwd`` is matters as soon as the model has Read."""
    model = Does([])
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5", tools=["Read"], permission_mode="dontAsk", setting_sources=[]
    )
    with Lab(model) as lab:
        orders = lab.cwd / "orders.txt"
        orders.write_text("IN-THE-WORKING-FOLDER", encoding="utf-8")
        model.calls.append(call("Read", file_path=str(orders)))
        async with ClaudeSDKClient(lab.seal(options)) as client:
            await client.query("go")
            _ = [message async for message in client.receive_response()]
        assert "IN-THE-WORKING-FOLDER" in tool_calls(lab.api.requests[-1])[0].result


# --- After a summary (lesson 8) -------------------------------------------------------------


@pytest.mark.parametrize(("lines", "is_whole"), [(10, True), (3_000, False)])
async def test_an_open_skill_comes_back_after_a_summary_if_it_is_short(
    tmp_path: Path, lines: int, is_whole: bool
) -> None:
    text = "THE-RULES\n" + "one more line of rules\n" * lines + "THE-LAST-LINE"
    ran = await run(
        plugin_in(tmp_path / "p", skill(text=text)),
        OPEN,
        *(call(PAGE, n=n) for n in range(14)),
        smallest_window=True,
        allowed_tools=[PAGE],
    )
    asked = [i for i, r in enumerate(ran.requests) if SUMMARY in json.dumps(r["messages"][-1])]
    after = json.dumps(ran.requests[asked[0] + 1])
    assert "THE-LAST-LINE" in json.dumps(ran.requests[asked[0] - 1])
    assert "THE-RULES" in after and ("THE-LAST-LINE" in after) is is_whole
    notice = "The text of these skills was cut short or left out to save room: desk:refund-rules"
    assert (notice in after) is not is_whole


async def test_a_file_that_was_read_does_not_come_back_after_a_summary(tmp_path: Path) -> None:
    plugin = plugin_in(tmp_path / "p", skill())
    limits = plugin / "skills" / "refund-rules" / "limits.json"
    limits.write_text("THE-LIMITS", encoding="utf-8")
    ran = await run(
        plugin,
        OPEN,
        call("Read", file_path=str(limits)),
        *(call(PAGE, n=n) for n in range(14)),
        smallest_window=True,
        tools=["Skill", "Read"],
        allowed_tools=[PAGE, f"Read(/{plugin}/skills/**)"],
    )
    asked = [i for i, r in enumerate(ran.requests) if SUMMARY in json.dumps(r["messages"][-1])]
    after = json.dumps(ran.requests[asked[0] + 1])
    assert "THE-LIMITS" in json.dumps(ran.requests[asked[0] - 1])
    assert "THE-LIMITS" not in after and "limits.json" in after


async def test_with_many_long_skills_the_first_ones_do_not_come_back(tmp_path: Path) -> None:
    names = [f"s{n}" for n in range(8)]
    text = "one more line of rules\n" * 1_200
    plugin = plugin_in(tmp_path / "p", *(skill(n, text=f"RULES-OF-{n}\n{text}") for n in names))
    ran = await run(
        plugin,
        *(call("Skill", skill=f"desk:{n}") for n in names),
        *(call(PAGE, n=n) for n in range(5)),
        smallest_window=True,
        skills=[f"desk:{n}" for n in names],
        allowed_tools=[PAGE],
    )
    asked = [i for i, r in enumerate(ran.requests) if SUMMARY in json.dumps(r["messages"][-1])]
    after = json.dumps(ran.requests[asked[0] + 1])
    back = [n for n in names if f"RULES-OF-{n}" in after]
    assert 0 < len(back) < len(names) and "RULES-OF-s0" not in after
    assert "left out to save room" in after

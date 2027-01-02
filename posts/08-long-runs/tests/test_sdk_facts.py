"""What the SDK and its CLI do by themselves. Run this first after raising the pin.

The lesson relies on each of these. They were found out by trying, with claude-agent-sdk 0.2.205,
which bundles Claude Code CLI 2.1.358. None of them uses the lesson's own agent.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import anyio
import pytest
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    Message,
    ProcessError,
    ResultError,
    ResultMessage,
    SystemMessage,
    create_sdk_mcp_server,
    tool,
)
from claude_agent_sdk.types import ContextUsageResponse, HookEvent

from long_runs.lab import BUNDLED_CLI, Lab
from long_runs.scripted_api import Block, Request, call, say
from long_runs.what_was_sent import (
    INTERRUPTED,
    asks_for_summary,
    says,
    summary_instructions,
    texts,
    tool_calls,
)

pytestmark = pytest.mark.anyio

AFTER_COMPACTION = cast(HookEvent, "SessionStart")
READ = "mcp__book__read_page"


@dataclass
class Reader:
    """A model that reads a number of pages, then stops."""

    pages: int
    read: int = 0

    def reply(self, request: Request) -> list[Block]:
        if asks_for_summary(request):
            return [say("<summary>THE-SUMMARY</summary>")]
        if self.read >= self.pages:
            return [say("done")]
        self.read += 1
        return [call(READ, n=self.read)]


@dataclass
class Run:
    requests: list[Request]
    messages: list[Message] = field(default_factory=list)
    usage: ContextUsageResponse | None = None

    @property
    def summaries(self) -> list[int]:
        return [i for i, request in enumerate(self.requests) if asks_for_summary(request)]

    def system_messages(self, subtype: str) -> list[dict[str, Any]]:
        found = [m for m in self.messages if isinstance(m, SystemMessage)]
        return [m.data for m in found if m.subtype == subtype]

    @property
    def results(self) -> list[ResultMessage]:
        return [m for m in self.messages if isinstance(m, ResultMessage)]


def book(characters: int) -> Any:
    @tool("read_page", "Read one page.", {"n": int})
    async def read_page(given: dict[str, Any]) -> dict[str, Any]:
        text = f"PAGE-{given['n']} " + "lorem ipsum " * (characters // 12) + "PAGE-END"
        return {"content": [{"type": "text", "text": text}]}

    return create_sdk_mcp_server("book", tools=[read_page])


async def read(
    pages: int = 14,
    *prompts: str,
    files: dict[str, str] | None = None,
    seal: Callable[[ClaudeAgentOptions], ClaudeAgentOptions] = lambda options: options,
    characters: int = 27_000,
    **changes: Any,
) -> Run:
    """Fourteen pages are enough to fill the smallest window once."""
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5",
        tools=[],
        mcp_servers={"book": book(characters)},
        allowed_tools=[READ],
        permission_mode="dontAsk",
        setting_sources=[],
    )
    with Lab(Reader(pages)) as lab:
        for name, text in (files or {}).items():
            (lab.cwd / name).write_text(text, encoding="utf-8")
        run = Run(lab.api.requests)
        async with ClaudeSDKClient(seal(lab.seal(replace(options, **changes)))) as client:
            for prompt in prompts or ("FIRST-PROMPT",):
                await client.query(prompt)
                run.messages += [message async for message in client.receive_response()]
            run.usage = await client.get_context_usage()
        return run


def adds(event: str, text: str) -> Callable[..., Any]:
    async def hook(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        output = {"hookEventName": event, "additionalContext": text}
        return cast(HookJSONOutput, {"hookSpecificOutput": output})

    return hook


def on(event: HookEvent, hook: Callable[..., Any], **matcher: Any) -> dict[str, Any]:
    return {"hooks": {event: [HookMatcher(hooks=[hook], **matcher)]}}


# --- What a summary does to a conversation ------------------------------------------------


async def test_the_first_prompt_is_gone_and_the_run_still_says_success() -> None:
    run = await read()
    (summary,) = run.summaries
    assert says(run.requests[summary], "FIRST-PROMPT")
    assert not any(says(request, "FIRST-PROMPT") for request in run.requests[summary + 1 :])
    assert says(run.requests[summary + 1], "THE-SUMMARY")
    assert [result.subtype for result in run.results] == ["success"]


async def test_the_last_tool_call_stays_word_for_word_and_the_others_go() -> None:
    run = await read()
    (summary,) = run.summaries
    after = json.dumps(run.requests[summary + 1])
    kept = [n for n in range(1, 15) if f"PAGE-{n} " in after]
    assert len(kept) == 1 and "PAGE-END" in after


async def test_one_system_message_tells_about_it() -> None:
    run = await read()
    (boundary,) = run.system_messages("compact_boundary")
    about = boundary["compact_metadata"]
    assert about["trigger"] == "auto"
    # Never a fixed number: the CLI adds its own estimate of what came in last.
    assert 50_000 < about["pre_tokens"] < 90_000
    assert 0 < about["post_tokens"] < 20_000


async def test_claude_code_itself_asks_for_the_rules_to_be_kept() -> None:
    """So a real model will often keep them. It's a request, and no more than that."""
    run = await read()
    (summary,) = run.summaries
    asked = "\n".join(texts(run.requests[summary])[-2:])
    assert "List ALL user messages that are not tool results" in asked
    assert "MUST be preserved verbatim in the summary" in asked


async def test_the_summary_names_a_file_with_the_whole_conversation() -> None:
    """An agent with a tool that reads files could look there. This one has none."""
    run = await read()
    (summary,) = run.summaries
    assert says(run.requests[summary + 1], "read the full transcript at:")


# --- When it happens ----------------------------------------------------------------------


async def test_the_smallest_window_is_a_hundred_thousand_tokens() -> None:
    run = await read(1)
    assert run.usage is not None
    assert (run.usage["maxTokens"], run.usage["autoCompactThreshold"]) == (100_000, 67_000)


async def test_without_a_setting_it_happens_far_later_than_in_any_demo(tmp_path: Path) -> None:
    def default_window(options: ClaudeAgentOptions) -> ClaudeAgentOptions:
        script = Path(str(options.cli_path)).read_text(encoding="utf-8")
        cli = tmp_path / "claude"
        cli.write_text(script.replace("CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000", ""))
        cli.chmod(0o700)
        return replace(options, cli_path=cli)

    run = await read(1, seal=default_window)
    assert run.usage is not None
    assert (run.usage["maxTokens"], run.usage["autoCompactThreshold"]) == (400_000, 367_000)


async def test_a_tool_result_over_fifty_thousand_characters_is_cut_to_a_preview() -> None:
    whole, cut = await read(1, characters=49_000), await read(1, characters=51_000)
    assert "PAGE-END" in json.dumps(whole.requests[-1])
    assert "PAGE-END" not in json.dumps(cut.requests[-1])


# --- What outlives it ---------------------------------------------------------------------


async def test_the_system_prompt_is_in_every_request() -> None:
    run = await read(system_prompt="THE-RULE")
    assert run.summaries
    assert all(says(request, "THE-RULE") for request in run.requests)


@pytest.mark.parametrize(
    ("sources", "loads_it"), [([], False), (["project"], True), (None, True)], ids=str
)
async def test_claude_md_outlives_it_only_if_it_was_loaded(
    sources: list[Any] | None, loads_it: bool
) -> None:
    run = await read(files={"CLAUDE.md": "THE-RULE"}, setting_sources=sources)
    (summary,) = run.summaries
    assert says(run.requests[0], "THE-RULE") is loads_it
    assert says(run.requests[summary + 1], "THE-RULE") is loads_it


@pytest.mark.parametrize("is_recorded", [True, False])
async def test_a_resumed_session_keeps_its_old_system_prompt(is_recorded: bool) -> None:
    """Unless ``snapshot`` is False. So a new rule can't simply go into the prompt on a resume."""

    def prompt(text: str) -> dict[str, Any]:
        return {"type": "custom", "prompt": text, **({} if is_recorded else {"snapshot": False})}

    model = Reader(1)
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5",
        tools=[],
        mcp_servers={"book": book(1_000)},
        allowed_tools=[READ],
        setting_sources=[],
    )
    with Lab(model) as lab:
        session = None
        for text in ("OLD-RULE", "NEW-RULE"):
            sealed = lab.seal(replace(options, system_prompt=cast(Any, prompt(text))))
            async with ClaudeSDKClient(replace(sealed, resume=session)) as client:
                await client.query("go")
                async for message in client.receive_response():
                    if isinstance(message, ResultMessage):
                        session = message.session_id
        assert says(lab.api.requests[-1], "OLD-RULE") is is_recorded
        assert says(lab.api.requests[-1], "NEW-RULE") is not is_recorded


# --- What the person says while the agent works --------------------------------------------


async def test_a_message_during_the_run_joins_it_and_is_lost_as_well() -> None:
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5",
        tools=[],
        mcp_servers={"book": book(27_000)},
        allowed_tools=[READ],
        setting_sources=[],
    )
    with Lab(Reader(14)) as lab:
        results = 0
        async with ClaudeSDKClient(lab.seal(options)) as client:
            await client.query("go")
            is_sent = False
            async for message in client.receive_response():
                if isinstance(message, AssistantMessage) and not is_sent:
                    is_sent = True
                    await client.query("SAID-MEANWHILE")
                results += isinstance(message, ResultMessage)
        run = Run(lab.api.requests)
        (summary,) = run.summaries
        assert results == 1
        assert says(run.requests[summary], "SAID-MEANWHILE")
        assert not any(says(r, "SAID-MEANWHILE") for r in run.requests[summary + 1 :])


# --- The hook after a compaction -------------------------------------------------------------


async def test_what_the_hook_adds_is_in_the_very_next_request() -> None:
    hook = adds("SessionStart", "PUT-BACK")
    run = await read(**on(AFTER_COMPACTION, hook, matcher="compact"))
    (summary,) = run.summaries
    assert not any(says(request, "PUT-BACK") for request in run.requests[: summary + 1])
    assert says(run.requests[summary + 1], "PUT-BACK")


async def test_it_runs_after_each_one_and_the_last_text_is_gone_by_then() -> None:
    times = 0

    async def hook(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        nonlocal times
        times += 1
        output = {"hookEventName": "SessionStart", "additionalContext": f"PUT-BACK-{times}."}
        return cast(HookJSONOutput, {"hookSpecificOutput": output})

    run = await read(28, **on(AFTER_COMPACTION, hook, matcher="compact"))
    first, second = run.summaries[:2]
    assert says(run.requests[first + 1], "PUT-BACK-1.")
    assert says(run.requests[second + 1], "PUT-BACK-2.")
    assert not says(run.requests[second + 1], "PUT-BACK-1.")


async def test_a_hook_after_a_tool_call_would_be_one_request_late() -> None:
    summed_up = False

    async def before(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        nonlocal summed_up
        summed_up = True
        return {}

    async def after_tool(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        if not summed_up:
            return {}
        output = {"hookEventName": "PostToolUse", "additionalContext": "PUT-BACK"}
        return cast(HookJSONOutput, {"hookSpecificOutput": output})

    hooks = {
        "PreCompact": [HookMatcher(hooks=[before])],
        "PostToolUse": [HookMatcher(hooks=[after_tool])],
    }
    run = await read(hooks=hooks)
    (summary,) = run.summaries
    assert not says(run.requests[summary + 1], "PUT-BACK")
    assert says(run.requests[summary + 2], "PUT-BACK")


@pytest.mark.parametrize("on_failure", ["continue", "block"])
async def test_a_hook_that_raises_does_not_stop_the_run(on_failure: str) -> None:
    async def hook(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        raise RuntimeError("the database is down")

    run = await read(**on(AFTER_COMPACTION, hook, matcher="compact", on_failure=on_failure))
    assert run.summaries and run.results[-1].result == "done"
    (warning,) = run.system_messages("informational")
    assert "failed" in warning["content"]


@pytest.mark.parametrize("length", [9_900, 10_100])
async def test_it_can_add_ten_thousand_characters_and_no_more(length: int) -> None:
    text = f"BEGIN{'x' * (length - 13)}THE-LAST"
    run = await read(**on(AFTER_COMPACTION, adds("SessionStart", text), matcher="compact"))
    (summary,) = run.summaries
    assert says(run.requests[summary + 1], "BEGIN")
    assert says(run.requests[summary + 1], "THE-LAST") is (length < 10_000)


# --- The hook before a compaction --------------------------------------------------------------


async def test_a_system_message_from_the_hook_joins_the_request_for_the_summary() -> None:
    async def hook(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        return {"systemMessage": "KEEP-THE-DATES"}

    run = await read(**on("PreCompact", hook))
    (summary,) = run.summaries
    assert "KEEP-THE-DATES" in summary_instructions(run.requests[summary])


async def test_additional_context_is_refused_there() -> None:
    run = await read(**on("PreCompact", adds("PreCompact", "KEEP-THE-DATES")))
    (summary,) = run.summaries
    assert not says(run.requests[summary], "KEEP-THE-DATES")
    assert "failed" in run.system_messages("informational")[0]["content"]


async def test_it_can_block_the_summary_and_is_asked_again_each_time() -> None:
    times = 0

    async def hook(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        nonlocal times
        times += 1
        return {"decision": "block", "reason": "not now"}

    run = await read(**on("PreCompact", hook))
    assert not run.summaries and times > 1


# --- Going further: a restart ---------------------------------------------------------------------


async def talk(lab: Lab, prompt: str, **changes: Any) -> Run:
    """One prompt in a Claude Code process of its own."""
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5",
        tools=[],
        mcp_servers={"book": book(27_000)},
        allowed_tools=[READ],
        setting_sources=[],
    )
    run = Run(lab.api.requests)
    async with ClaudeSDKClient(lab.seal(replace(options, **changes))) as client:
        await client.query(prompt)
        run.messages = [message async for message in client.receive_response()]
    return run


async def test_a_resumed_session_still_has_what_the_hook_put_back() -> None:
    hook = adds("SessionStart", "PUT-BACK")
    with Lab(Reader(14)) as lab:
        first = await talk(lab, "go", **on(AFTER_COMPACTION, hook, matcher="compact"))
        assert first.summaries
        await talk(lab, "go on", resume=first.results[-1].session_id)
        last = lab.api.requests[-1]
        assert says(last, "THE-SUMMARY") and says(last, "PUT-BACK") and says(last, "go on")


async def test_our_hook_does_not_run_when_a_session_starts_or_is_resumed() -> None:
    """Even without a matcher. So a resumed session has to get what it needs in the prompt."""
    sources: list[str] = []

    async def hook(given: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        sources.append(cast(dict[str, Any], given)["source"])
        return {}

    with Lab(Reader(14)) as lab:
        first = await talk(lab, "go", **on(AFTER_COMPACTION, hook))
        session = first.results[-1].session_id
        await talk(lab, "go on", resume=session, **on(AFTER_COMPACTION, hook))
    assert sources == ["compact"]


async def test_a_new_system_prompt_arrives_with_the_next_compaction() -> None:
    model = Reader(1)
    with Lab(model) as lab:
        first = await talk(lab, "go", system_prompt="OLD-RULE")
        model.pages = 16
        session = first.results[-1].session_id
        await talk(lab, "go on", system_prompt="NEW-RULE", resume=session)
        (summary,) = Run(lab.api.requests).summaries
        assert all(says(r, "OLD-RULE") for r in lab.api.requests[:summary])
        after = lab.api.requests[summary + 1 :]
        assert after and all(says(r, "NEW-RULE") and not says(r, "OLD-RULE") for r in after)


async def test_a_call_that_was_cut_off_is_reported_as_unknown() -> None:
    session = str(uuid4())
    with Lab(Reader(3)) as lab:

        @tool("read_page", "Read one page.", {"n": int})
        async def read_page(_: dict[str, Any]) -> dict[str, Any]:
            await anyio.sleep(1)  # the CLI writes its file a little later than it works
            await lab.kill_claude_code()
            raise AssertionError("it never gets here")

        server = create_sdk_mcp_server("book", tools=[read_page])
        with pytest.raises(ProcessError):
            await talk(lab, "go", mcp_servers={"book": server}, session_id=session)
        await talk(lab, "go on", resume=session)
        after = next(r for r in lab.api.requests if says(r, "go on"))
        (cut_off,) = tool_calls(after)
        assert cut_off.failed
        assert INTERRUPTED in cut_off.result and "its outcome is unknown" in cut_off.result


async def test_resuming_a_session_that_is_not_on_this_disk_raises() -> None:
    with Lab(Reader(1)) as lab:
        with pytest.raises(ResultError) as raised:
            await talk(lab, "go", resume=str(uuid4()))
        assert "No conversation found with session ID" in raised.value.errors[0]
        assert not lab.api.requests


# --- Going further: too much to put back -----------------------------------------------------


@pytest.mark.parametrize(("emoji", "is_whole"), [(5_000, True), (5_001, False)])
async def test_most_emoji_count_as_two_characters(emoji: int, is_whole: bool) -> None:
    text = "\N{GRINNING FACE}" * (emoji - 4) + "THE-LAST"
    run = await read(**on(AFTER_COMPACTION, adds("SessionStart", text), matcher="compact"))
    (summary,) = run.summaries
    assert says(run.requests[summary + 1], "THE-LAST") is is_whole


@pytest.mark.parametrize("is_one_matcher", [True, False])
async def test_the_limit_is_per_hook_and_they_arrive_as_they_finish(is_one_matcher: bool) -> None:
    def page(name: str, wait: float) -> Callable[..., Any]:
        async def hook(_: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
            await anyio.sleep(wait)
            text = f"{name}-BEGIN{'x' * 9_000}{name}-END"
            output = {"hookEventName": "SessionStart", "additionalContext": text}
            return cast(HookJSONOutput, {"hookSpecificOutput": output})

        return hook

    hooks = [page("SLOW", 0.5), page("FAST", 0)]
    matchers = (
        [HookMatcher(matcher="compact", hooks=hooks)]
        if is_one_matcher
        else [HookMatcher(matcher="compact", hooks=[hook]) for hook in hooks]
    )
    run = await read(hooks={AFTER_COMPACTION: matchers})
    (summary,) = run.summaries
    told = "\n".join(texts(run.requests[summary + 1]))
    assert "SLOW-END" in told and "FAST-END" in told
    assert told.index("FAST-BEGIN") < told.index("SLOW-BEGIN")


# --- Traps of the lab itself ---------------------------------------------------------------------


async def test_a_failed_model_call_also_ends_as_success() -> None:
    class Broken:
        def reply(self, request: Request) -> list[Block]:
            raise ValueError("a bug in the script")

    with Lab(Broken()) as lab:
        async with ClaudeSDKClient(lab.seal(ClaudeAgentOptions(tools=[]))) as client:
            await client.query("go")
            results = [m async for m in client.receive_response() if isinstance(m, ResultMessage)]
        assert len(lab.api.crashes) >= 1
    assert results[0].subtype == "success" and results[0].is_error
    assert str(results[0].result).startswith("API Error")


def test_the_bundled_cli_is_the_one_the_lesson_names() -> None:
    version = (BUNDLED_CLI.parent / "claude.version").read_text(encoding="utf-8")
    assert "2.1.358" in version

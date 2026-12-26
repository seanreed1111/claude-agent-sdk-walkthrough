"""One run per specialist: the contract sits on the SDK's own structured output.

``ClaudeTeam.ask()`` is an ordinary async function with a typed argument and a typed result.
Python code can call it, and so can an agent, through ``make_team_server()``.
"""

from __future__ import annotations

import json
from typing import Any, Protocol, assert_never
from uuid import uuid4

import anyio
from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKError,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    McpSdkServerConfig,
    ResultMessage,
    SdkMcpTool,
    ToolAnnotations,
    create_sdk_mcp_server,
    tool,
)

from dep_doctor.config import Settings
from dep_doctor.contracts import (
    FILINGS,
    Assignment,
    ChangesReport,
    Done,
    Failed,
    Lost,
    Review,
    Role,
    json_schema,
)
from dep_doctor.desk import Desk, Refused
from dep_doctor.evidence import Lookups, NotAccepted
from dep_doctor.handoffs import Tries, as_json, assignment_problem, check_review, deny
from dep_doctor.keys import ApiKeyProvider
from dep_doctor.permissions import tool_problem
from dep_doctor.review import decide
from dep_doctor.runner import AgentRunner
from dep_doctor.sources import Sources
from dep_doctor.specialists import LOOKUPS, SOURCE_TOOLS, SOURCES_KEY, SPECIALISTS
from dep_doctor.subagents import SUPERVISOR_RULES, base_options
from dep_doctor.tools import make_sources_server, text_result

TEAM_KEY = "team"


class Team(Protocol):
    """Anything that can work on a case the desk has opened."""

    async def ask(self, desk: Desk, task_id: str) -> Done | Failed | Lost: ...


class ClaudeTeam:
    """``Team`` with a run of its own for every task."""

    def __init__(
        self,
        settings: Settings,
        key_provider: ApiKeyProvider,
        sources: Sources,
        runner: AgentRunner,
    ) -> None:
        self._settings = settings
        self._key_provider = key_provider
        self._sources = sources
        self._runner = runner
        self._slots = anyio.CapacityLimiter(settings.max_parallel)
        self.spent_usd = 0.0
        self.is_estimate = False  # True once a run ended without telling what it cost

    async def ask(self, desk: Desk, task_id: str) -> Done | Failed | Lost:
        """Always returns an outcome. Whatever goes wrong inside becomes a ``Lost``."""
        async with self._slots:
            left = self._settings.max_budget_usd - self.spent_usd
            if left <= 0:
                return Lost(kind="budget", detail="The review's budget was used up before this.")
            budget = min(left, self._settings.specialist_max_budget_usd)
            with anyio.move_on_after(self._settings.specialist_timeout_seconds):
                return await self._run(desk, task_id, budget)
            self._charge_in_full(budget)
            return Lost(kind="timed_out", detail="It took longer than its time limit.")

    def _charge_in_full(self, budget: float) -> None:
        """No result, no bill. Assume the worst, or a stuck team could spend forever."""
        self.spent_usd += budget
        self.is_estimate = True

    async def _run(self, desk: Desk, task_id: str, budget: float) -> Done | Failed | Lost:
        case = desk.cases[task_id]
        prompt = json.dumps({"task": case.task.model_dump()})
        lookups = Lookups(desk.project_dir)
        options = self._options(desk, task_id, budget, lookups)
        result: ResultMessage | None = None
        try:
            async for message in self._runner.run(prompt, options):
                if isinstance(message, ResultMessage):
                    result = message
        except ClaudeSDKError:
            result = None
        if result is None:
            self._charge_in_full(budget)
            return Lost(kind="crashed", detail="The specialist's process ended unexpectedly.")
        self.spent_usd += result.total_cost_usd or 0.0
        if result.structured_output is not None and not result.is_error:
            try:
                return desk.read(task_id, FILINGS[case.role], result.structured_output, lookups)
            except NotAccepted:
                return desk.invalid_report(task_id)
        if result.subtype == "error_max_structured_output_retries":
            return desk.invalid_report(task_id)
        return _lost(result)

    def _options(
        self, desk: Desk, task_id: str, budget: float, lookups: Lookups
    ) -> ClaudeAgentOptions:
        role = desk.cases[task_id].role
        specialist = SPECIALISTS[role]

        async def before_tool(
            data: HookInput, tool_use_id: str | None, context: HookContext
        ) -> HookJSONOutput:
            assert data["hook_event_name"] == "PreToolUse"
            if data["tool_name"] == "StructuredOutput":
                try:
                    desk.read(task_id, FILINGS[role], data["tool_input"], lookups)
                except NotAccepted as exc:
                    return deny(f"Not accepted. Correct this and answer again.\n{exc}")
                return {}
            allowed = (*specialist.tools, "ToolSearch")
            problem = tool_problem(desk.project_dir, allowed, data["tool_name"], data["tool_input"])
            return deny(problem) if problem else {}

        async def after_lookup(
            data: HookInput, tool_use_id: str | None, context: HookContext
        ) -> HookJSONOutput:
            assert data["hook_event_name"] == "PostToolUse"
            lookups.note(data["tool_name"], data["tool_input"])
            return {}

        return ClaudeAgentOptions(
            system_prompt=specialist.prompt("Your final answer is the outcome of the task."),
            model=self._settings.specialist_model,
            max_turns=self._settings.specialist_max_turns,
            max_budget_usd=budget,
            cwd=desk.project_dir,
            tools=[name for name in specialist.tools if not name.startswith("mcp__")],
            mcp_servers={SOURCES_KEY: make_sources_server(self._sources)},
            allowed_tools=[name for name in SOURCE_TOOLS if name in specialist.tools],
            hooks={
                "PreToolUse": [HookMatcher(hooks=[before_tool], on_failure="block")],
                "PostToolUse": [HookMatcher(matcher=LOOKUPS, hooks=[after_lookup])],
            },
            output_format={"type": "json_schema", "schema": json_schema(FILINGS[role])},
            **base_options(self._settings, self._key_provider),
        )


def _lost(result: ResultMessage) -> Lost:
    """What a run without a usable answer means."""
    match result.subtype:
        case "error_max_turns":
            return Lost(kind="turn_limit", detail="It ran out of turns before answering.")
        case "error_max_budget_usd":
            return Lost(kind="budget", detail="It reached its spending limit before answering.")
        case "success" if not result.is_error:
            return Lost(kind="no_report", detail="It stopped without an answer in the format.")
        case _:
            return Lost(kind="api_error", detail="Its run ended on an API error.")


async def consult(desk: Desk, team: Team, role: Role, assignment: Assignment) -> str:
    """One assignment, one outcome on file. Returns the id of the case."""
    task_id = uuid4().hex
    desk.assign(task_id, role, assignment)
    desk.file(task_id, await team.ask(desk, task_id))
    return task_id


# --- Supervisor 1: Python ---------------------------------------------------------------


async def review_in_python(desk: Desk, team: Team) -> Review:
    """The plan is known, so ordinary code runs it: no model decides whom to ask."""

    async def ask(role: Role, package: str) -> Done | Failed | Lost:
        while True:
            case = desk.cases[await consult(desk, team, role, Assignment(package=package))]
            outcome = case.outcome
            match outcome:
                case Failed(next_step="retry") | Lost(next_step="retry"):
                    if desk.attempts(role, package) < desk.max_attempts:
                        continue
                    return outcome
                case Done() | Failed() | Lost():
                    return outcome
                case None:
                    raise AssertionError("consult() always files an outcome")
                case _:
                    assert_never(outcome)

    async def review_package(package: str) -> None:
        async with anyio.create_task_group() as group:
            group.start_soon(ask, "security", package)
            changes = await ask("changes", package)
            if isinstance(changes, ChangesReport) and changes.breaking:
                await ask("usage", package)

    async with anyio.create_task_group() as group:
        for package in desk.upgrades:
            group.start_soon(review_package, package)
    return decide(desk)


# --- Supervisor 2: an agent that calls ask() as a tool ----------------------------------


def make_team_server(desk: Desk, team: Team) -> McpSdkServerConfig:
    """One tool per specialist. The SDK checks the input, because a tool has a schema."""

    def ask_tool(role: Role) -> SdkMcpTool[Any]:
        @tool(
            f"ask_{role}",
            SPECIALISTS[role].description,
            json_schema(Assignment),
            # Claude Code runs calls side by side only for tools marked read-only.
            annotations=ToolAnnotations(readOnlyHint=True),
        )
        async def ask(args: dict[str, Any]) -> dict[str, Any]:
            assignment = Assignment.model_validate(args)  # the hook has checked it already
            try:
                case = desk.cases[await consult(desk, team, role, assignment)]
            except Refused as exc:  # two calls for the same work in one turn
                return text_result(str(exc), is_error=True)
            assert case.outcome is not None
            return text_result(as_json(case.outcome))

        return ask

    return create_sdk_mcp_server(
        name=TEAM_KEY, version="1.0.0", tools=[ask_tool(role) for role in SPECIALISTS]
    )


def build_team_options(
    settings: Settings, key_provider: ApiKeyProvider, desk: Desk, team: Team
) -> ClaudeAgentOptions:
    """An agent supervisor whose only tools are its specialists."""
    tries = Tries(desk, settings.max_tries)
    roles = {f"mcp__{TEAM_KEY}__ask_{role}": role for role in SPECIALISTS}

    async def before_tool(
        data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        assert data["hook_event_name"] == "PreToolUse"
        name = data["tool_name"]
        if name == "StructuredOutput":
            return check_review(desk, data["tool_input"])
        role = roles[name]
        raw = json.dumps(data["tool_input"])
        return tries.check(role, assignment_problem(desk, role, raw)) or {}

    return ClaudeAgentOptions(
        system_prompt="You lead a team that reviews dependency upgrades. You can't look anything "
        f"up yourself: each specialist is one of your tools.\n\n{SUPERVISOR_RULES}",
        model=settings.model,
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        cwd=desk.project_dir,
        tools=[],
        mcp_servers={TEAM_KEY: make_team_server(desk, team)},
        allowed_tools=list(roles),
        hooks={"PreToolUse": [HookMatcher(hooks=[before_tool], on_failure="block")]},
        output_format={"type": "json_schema", "schema": json_schema(Review)},
        **base_options(settings, key_provider),
    )

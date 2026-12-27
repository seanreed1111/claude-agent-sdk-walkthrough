"""The three tools the program gives its agents, served by an in-process MCP server."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool
from pydantic import Field

from dep_doctor.checks import ProjectChecks
from dep_doctor.contracts import Contract, ShortText, Verdict, json_schema
from dep_doctor.job import Job
from dep_doctor.person import Person

SERVER_KEY = "job"
RUN_TESTS = f"mcp__{SERVER_KEY}__run_tests"
ASK_OWNER = f"mcp__{SERVER_KEY}__ask_owner"
FILE_VERDICT = f"mcp__{SERVER_KEY}__file_verdict"

# The program words the question, so a yes always means what the program thinks it means.
MAY_EDIT_CODE = "This upgrade may need changes to your code, not only to the pins. Allow them?"


class NoInput(Contract):
    pass


class CodeQuestion(Contract):
    """Asks one thing: may this project's code be edited?"""

    reason: ShortText = Field(description="Why the upgrade needs a code change")


def text_result(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}


def one_line(text: str) -> str:
    """Text from a model, safe to print: one line, no control characters."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def make_server(
    job: Job, checks: ProjectChecks, person: Person, review_state: Callable[[], str | None]
) -> McpSdkServerConfig:
    @tool(
        "run_tests",
        "Run the project's tests on the files as they are now.",
        json_schema(NoInput),
    )
    async def run_tests(args: dict[str, Any]) -> dict[str, Any]:
        state = job.workspace.state()
        result = await checks.run_tests(job.workspace.root)
        if job.workspace.state() != state:
            return text_result("The files changed while the tests ran. Run them again.")
        job.tests[state] = result.ok
        job.fact("tests_ran", version=state, ok=result.ok, output=result.output)
        job.say(f"tests {'passed' if result.ok else 'failed'} on version {state}")
        return text_result(f"{'PASSED' if result.ok else 'FAILED'}\n{result.output}")

    @tool(
        "ask_owner",
        "Ask the project's owner whether you may edit its code. They answer yes or no.",
        json_schema(CodeQuestion),
    )
    async def ask_owner(args: dict[str, Any]) -> dict[str, Any]:
        reason = one_line(CodeQuestion.model_validate(args).reason)
        if job.brief.may_edit_code is None:
            answer = await person.decide(MAY_EDIT_CODE, reason)
            job.fact("owner_answered", question="may_edit_code", answer=answer)
            if answer is None:
                job.is_decision_pending = True
                job.say(f"question left open: {MAY_EDIT_CODE}")
                return text_result("Nobody can answer now. Report blocked: decision_needed.")
            job.brief = job.brief.model_copy(update={"may_edit_code": answer})
            job.is_decision_pending = False
            job.say(f"the owner says {'yes' if answer else 'no'} to editing the code")
        return text_result(
            "Yes, you may edit the code. Not the tests."
            if job.brief.may_edit_code
            else "No. The code stays as it is."
        )

    @tool("file_verdict", "Hand in your verdict on the change.", json_schema(Verdict))
    async def file_verdict(args: dict[str, Any]) -> dict[str, Any]:
        verdict = Verdict.model_validate(args)
        state = review_state()
        if state is None or state != job.workspace.state():
            return text_result("The files changed during the review. This verdict doesn't count.")
        job.reviews[state] = verdict
        job.fact("verdict_filed", review=job.reviews_opened, version=state, **verdict.model_dump())
        what = "approved" if verdict.approved else f"objected: {one_line(verdict.objection or '')}"
        job.say(f"reviewer {what}")
        return text_result("Filed. You are done: answer with the single word 'filed'.")

    return create_sdk_mcp_server(
        name=SERVER_KEY, version="1.0.0", tools=[run_tests, ask_owner, file_verdict]
    )

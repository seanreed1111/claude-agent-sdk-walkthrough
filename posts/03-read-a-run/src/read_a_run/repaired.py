"""The same nightly audit with every choice made on purpose. Compare it with ``flawed.py``."""

from __future__ import annotations

from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, HookMatcher
from claude_agent_sdk import query as sdk_query

from read_a_run.config import Settings
from read_a_run.guard import block_secrets
from read_a_run.models import REPORT_SCHEMA, AuditReport
from read_a_run.outcome import file_stamp, last_result, read_outcome
from read_a_run.runner import RunQuery


class AuditFailed(RuntimeError):
    """The run ended, and the job isn't done."""


def build_options(repo: Path, settings: Settings) -> ClaudeAgentOptions:
    env = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
    if settings.anthropic_api_key is not None:
        env["ANTHROPIC_API_KEY"] = settings.anthropic_api_key.get_secret_value()
    return ClaudeAgentOptions(
        cwd=repo,
        # What exists.
        tools=["Read", "Glob", "Write"],
        # Who says yes: this list, and nobody else. Reads inside cwd need no entry.
        # A path rule for the Write tool is spelled Edit(...).
        permission_mode="dontAsk",
        allowed_tools=["Edit(/report.md)"],
        # What it loads: nothing from this machine, nothing from the repo's own settings.
        setting_sources=[],
        strict_mcp_config=True,
        env=env,
        # Whose words: the ticket comes from outside, so @ and / mean nothing special in it.
        verbatim_prompts=True,
        # The guard, registered so that it runs and fails closed, with a rule as backup.
        hooks={
            "PreToolUse": [HookMatcher(matcher="Read", hooks=[block_secrets], on_failure="block")]
        },
        disallowed_tools=["Read(.env*)"],
        # What stops it, and which model it is.
        model=settings.model,
        max_turns=settings.max_turns,
        max_budget_usd=settings.max_budget_usd,
        # What comes back.
        output_format={"type": "json_schema", "schema": REPORT_SCHEMA},
    )


async def nightly_audit(
    repo: Path, ticket: str, settings: Settings, query: RunQuery = sdk_query
) -> AuditReport:
    report_file = repo / "report.md"
    before = file_stamp(report_file)
    result = await last_result(
        query(
            prompt=f"Audit this repo, then write report.md. Ticket: {ticket}",
            options=build_options(repo, settings),
        )
    )
    outcome = read_outcome(result, wrote_report=file_stamp(report_file) != before)
    print(f"Audit: {outcome}")
    if outcome.problem is not None:
        raise AuditFailed(outcome.problem)
    return AuditReport.model_validate(result.structured_output)

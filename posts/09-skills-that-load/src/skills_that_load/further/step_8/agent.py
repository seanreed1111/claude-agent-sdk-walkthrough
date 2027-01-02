"""Step 8: what a skill brings along can't widen what this agent may do."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    ResultMessage,
)

from skills_that_load.base_options import base_options
from skills_that_load.config import Settings
from skills_that_load.desk import HelpDesk
from skills_that_load.lab import Seal
from skills_that_load.report import Report
from skills_that_load.tools import REFUND

HERE = Path(__file__).resolve().parent  # also the plugin: .claude-plugin/plugin.json and skills/
SKILLS = ["desk:refund-rules", "desk:damaged-parcels"]
SETTINGS = {
    # A plugin's or a skill's own hooks are commands that run on your machine. Yours are functions,
    # and they stay on.
    "disableAllHooks": True,
    "disableSkillShellExecution": True,  # commands inside a skill's text
    # "@/some/file" in a skill's text brings the file along, and no hook is asked. Only this is.
    "permissions": {"deny": ["Read(//**/.env)", "Read(~/.ssh/**)", "Read(~/.aws/**)"]},
}
LIMITS = HERE / "skills" / "refund-rules" / "limits.json"  # the model reads the same file


def belongs_to_a_skill(path: str) -> bool:
    return Path(path).resolve().is_relative_to(HERE / "skills")  # ".." and links are followed


class Agent:
    def __init__(self, desk: HelpDesk, settings: Settings) -> None:
        self._desk = desk
        self._settings = settings
        self._opened: list[str] = []
        self._to_reopen: set[str] = set()  # opened before the last summary, and not since

    def options(self) -> ClaudeAgentOptions:
        base = base_options(self._desk, self._settings)
        return replace(
            base,
            plugins=[{"type": "local", "path": str(HERE)}],
            tools=["Skill", "Read"],  # without "Skill", the model isn't told that there are skills
            allowed_tools=[*base.allowed_tools, f"Read(/{HERE}/skills/**)"],  # "//" is the root
            settings=json.dumps(SETTINGS),
            skills=SKILLS,  # by name. "all" would add the ones that Claude Code brings along
            hooks={
                "PreToolUse": [
                    HookMatcher(matcher=REFUND, hooks=[self._guard], on_failure="block"),
                    HookMatcher(matcher="Read", hooks=[self._guard_read], on_failure="block"),
                ],
                "PreCompact": [HookMatcher(hooks=[self._note_summary])],
                "PostToolUse": [HookMatcher(matcher="Skill", hooks=[self._note_opened])],
            },
        )

    async def _note_opened(self, call: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        """Runs after a skill was opened. A try that failed doesn't get here."""
        assert call["hook_event_name"] == "PostToolUse"
        name = call["tool_input"]["skill"]
        if ":" not in name:  # the model may leave out the plugin
            name = f"desk:{name}"
        if name not in self._opened:
            self._opened.append(name)
        self._to_reopen.discard(name)
        return {}

    async def _note_summary(self, _: HookInput, __: str | None, ___: HookContext) -> HookJSONOutput:
        """Runs before a summary. What comes back of a skill after it can be cut."""
        self._to_reopen = set(self._opened)
        return {}

    async def _guard(self, call: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        """Runs before every refund, whatever the model has read or decided."""
        assert call["hook_event_name"] == "PreToolUse"
        if "desk:refund-rules" not in self._opened:
            return self._refuse("Open the skill desk:refund-rules first, then decide again.")
        if self._to_reopen:
            name = min(self._to_reopen)
            return self._refuse(f"Open the skill {name} again, then decide again.")
        ticket = self._desk.ticket(call["tool_input"]["ticket"])
        limits = json.loads(LIMITS.read_text(encoding="utf-8"))  # each time, as the model does
        if not 0 < call["tool_input"]["amount_usd"] <= ticket.price_usd:
            return self._refuse("Pay back what the customer paid, and no more.")
        if ticket.days_since_delivery > limits["refund_days"]:
            return self._refuse("It's too late for a refund. Send a voucher.")
        if ticket.price_usd > limits["refund_limit_usd"]:
            return self._refuse("That's more than you may refund. Hand the ticket over.")
        return {}

    async def _guard_read(self, call: HookInput, _: str | None, __: HookContext) -> HookJSONOutput:
        """A skill can allow itself a tool. Against a call of the model's, this hook is stronger."""
        assert call["hook_event_name"] == "PreToolUse"
        if belongs_to_a_skill(call["tool_input"]["file_path"]):
            return {}
        return self._refuse("You may only read files that belong to your skills.")

    def _refuse(self, reason: str) -> HookJSONOutput:
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }

    async def _missing_skills(self, client: ClaudeSDKClient) -> tuple[str, ...]:
        """Asks Claude Code what the model will be told. No model is called for this."""
        usage = await client.get_context_usage()
        offered = {s["name"] for s in (usage.get("skills") or {}).get("skillFrontmatter", [])}
        return tuple(name for name in SKILLS if name not in offered)

    async def run(self, request: str, seal: Seal) -> Report:
        """Do one job. ``seal`` is how the lab keeps the run away from your key and the real API."""
        report = Report(answer="", outcome="no result")
        self._opened.clear()
        self._to_reopen.clear()
        async with ClaudeSDKClient(seal(self.options())) as client:
            if missing := await self._missing_skills(client):
                return Report(answer="", outcome="skills missing", missing=missing)
            await client.query(request)
            async for message in client.receive_response():
                if isinstance(message, ResultMessage):
                    report = Report(message.result or "", message.subtype, tuple(self._opened))
        return report

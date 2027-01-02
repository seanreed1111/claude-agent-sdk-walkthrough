"""Pays invoices. A payment over LIMIT needs the owner's yes."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any, Literal
from uuid import uuid4

from claude_agent_sdk import (
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    McpSdkServerConfig,
    ResultMessage,
    create_sdk_mcp_server,
    tool,
)

from approvals_that_wait.agent import Office, Prompt

LIMIT = 500  # dollars
PAY = "mcp__bank__pay_invoice"


def _text(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}


def _bank_tools(office: Office) -> McpSdkServerConfig:
    @tool("pay_invoice", "Pay one invoice.", {"invoice": str, "amount": float})
    async def pay_invoice(given: dict[str, Any]) -> dict[str, Any]:
        await office.bank.pay(given["invoice"], given["amount"])
        return _text("Paid.")

    return create_sdk_mcp_server("bank", tools=[pay_invoice])


def _question(office: Office, given: dict[str, Any]) -> str:
    """What will happen, from the call itself. Not from what the agent says about it."""
    invoice = office.bank.invoice(given["invoice"])
    supplier = invoice.supplier if invoice else "a supplier that the bank doesn't know"
    return f"Pay {given['amount']:,.2f} USD to {supplier} for invoice {given['invoice']}?"


def _decide(decision: Literal["allow", "deny", "defer"], reason: str = "") -> HookJSONOutput:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def _gate(office: Office) -> HookMatcher:
    """Runs before every payment, on the first day and on every later one."""

    async def gate(call: HookInput, call_id: str | None, _: HookContext) -> HookJSONOutput:
        assert call["hook_event_name"] == "PreToolUse"
        if call["tool_input"]["amount"] <= LIMIT:
            return _decide("allow")
        request = office.book.find(call_id or "")
        if request is None or request.answer is None:
            return _decide("defer")  # the run ends here, and the call waits on disk
        return _decide("allow") if request.answer else _decide("deny", request.reason)

    return HookMatcher(matcher=PAY, hooks=[gate])


async def _run(office: Office, prompt: Prompt, **which: Any) -> None:
    """Runs the agent until it's done, or until a payment waits for the owner."""
    options = replace(
        office.options,
        mcp_servers={"bank": _bank_tools(office)},
        allowed_tools=[PAY],
        permission_mode="dontAsk",
        hooks={"PreToolUse": [_gate(office)]},
        **which,
    )
    async for message in office.query(prompt=prompt, options=options):
        if isinstance(message, ResultMessage) and (call := message.deferred_tool_use):
            question = _question(office, call.input)
            office.book.ask(call.id, message.session_id, question, office.today)


async def _no_prompt() -> AsyncIterator[dict[str, Any]]:
    return
    yield  # makes this an async generator, which yields nothing


async def start(office: Office, mail: str) -> None:
    """A mail has arrived: run the agent on it."""
    await _run(office, mail, session_id=str(uuid4()))


async def resume(office: Office) -> None:
    """A new day: go on with what the owner has answered."""
    for request in office.book.answered():
        await _run(office, _no_prompt(), resume=request.session)
        office.book.close(request.call_id)

"""Pays invoices. A payment over LIMIT needs the owner's yes."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import timedelta
from typing import Any, Literal
from uuid import uuid4

from claude_agent_sdk import (
    DeferredToolUse,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    McpSdkServerConfig,
    PreToolUseHookInput,
    ResultMessage,
    create_sdk_mcp_server,
    tool,
)

from approvals_that_wait.agent import Office, Prompt

LIMIT = 500  # dollars
VALID_FOR = timedelta(days=7)
PAY = "mcp__bank__pay_invoice"

logger = logging.getLogger(__name__)


def _text(text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "is_error": is_error}


def _bank_tools(office: Office) -> McpSdkServerConfig:
    @tool("pay_invoice", "Pay one invoice.", {"invoice": str, "amount": float})
    async def pay_invoice(given: dict[str, Any]) -> dict[str, Any]:
        invoice = office.bank.invoice(given["invoice"])  # as it is now, not when we asked
        if invoice is None or invoice.status != "open":
            status = invoice.status if invoice else "unknown"
            return _text(f"Not paid: the invoice is {status} by now.", is_error=True)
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


def _what_is_wrong(office: Office, given: dict[str, Any]) -> str | None:
    """A call that makes no sense. No answer of the owner could repair it."""
    amount = given.get("amount")
    if not isinstance(amount, int | float) or amount <= 0:
        return "The amount has to be a number above 0."
    if office.bank.invoice(str(given.get("invoice"))) is None:
        return "The bank doesn't know this invoice."
    return None


def _gate(office: Office) -> HookMatcher:
    """Runs before every payment, on the first day and on every later one."""

    def decide(call: PreToolUseHookInput, call_id: str) -> HookJSONOutput:
        if wrong := _what_is_wrong(office, call["tool_input"]):
            return _decide("deny", wrong)
        if call["tool_input"]["amount"] <= LIMIT:
            return _decide("allow")
        request = office.book.find(call_id)
        if request is None or request.answer is None:
            return _decide("defer")  # the run ends here, and the call waits on disk
        if not request.answer:
            return _decide("deny", request.reason)
        if request.answered_on is None or office.today - request.answered_on > VALID_FOR:
            return _decide("deny", "The yes is too old. Make the call again, to ask once more.")
        return _decide("allow")

    async def gate(call: HookInput, call_id: str | None, _: HookContext) -> HookJSONOutput:
        assert call["hook_event_name"] == "PreToolUse"
        try:
            return decide(call, call_id or "")
        except Exception as exc:
            logger.warning("No decision about %s, so it waits: %r", call_id, exc)
            return _decide("defer")  # no answer isn't a yes. The next round tries again

    return HookMatcher(matcher=PAY, hooks=[gate])


async def _run(office: Office, prompt: Prompt, **which: Any) -> DeferredToolUse | None:
    """Runs the agent until it's done, or until a payment waits. Returns the one that waits."""
    result = None
    options = replace(
        office.options,
        mcp_servers={"bank": _bank_tools(office)},
        permission_mode="dontAsk",  # what the gate doesn't allow is refused
        hooks={"PreToolUse": [_gate(office)]},
        **which,
    )
    async for message in office.query(prompt=prompt, options=options):
        if isinstance(message, ResultMessage):
            result = message
            if call := message.deferred_tool_use:
                question = _question(office, call.input)
                office.book.ask(call.id, message.session_id, question, office.today)
    if result is None:  # it was cut off earlier, and the call doesn't wait any more
        raise RuntimeError("there was nothing to go on with")
    return result.deferred_tool_use


async def _no_prompt() -> AsyncIterator[dict[str, Any]]:
    return
    yield  # makes this an async generator, which yields nothing


async def start(office: Office, mail: str) -> None:
    """A mail has arrived: run the agent on it."""
    await _run(office, mail, session_id=str(uuid4()))


async def resume(office: Office) -> None:
    """A new day: go on with what the owner has answered."""
    for request in office.book.answered():
        if not office.book.take(request.call_id):
            continue  # another copy of this program was faster
        # If the program or the run breaks here, it stays taken. Whether the money has left is for
        # a person to find out.
        try:
            waiting = await _run(office, _no_prompt(), resume=request.session)
        except Exception as exc:
            logger.warning("Nobody knows how this ended: %s %r", request.question, exc)
            continue
        if waiting is not None and waiting.id == request.call_id:
            office.book.release(request.call_id)
        else:
            office.book.close(request.call_id)

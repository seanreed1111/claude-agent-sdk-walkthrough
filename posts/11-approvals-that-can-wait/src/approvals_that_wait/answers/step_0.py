"""Pays invoices. A payment over LIMIT needs the owner's yes."""

from __future__ import annotations

from dataclasses import replace
from typing import Any
from uuid import uuid4

import anyio
from claude_agent_sdk import (
    McpSdkServerConfig,
    PermissionResult,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
    create_sdk_mcp_server,
    tool,
)

from approvals_that_wait.agent import Office

LIMIT = 500  # dollars


def _text(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}


def _bank_tools(office: Office) -> McpSdkServerConfig:
    @tool("pay_invoice", "Pay one invoice.", {"invoice": str, "amount": float})
    async def pay_invoice(given: dict[str, Any]) -> dict[str, Any]:
        await office.bank.pay(given["invoice"], given["amount"])
        return _text("Paid.")

    return create_sdk_mcp_server("bank", tools=[pay_invoice])


def _question(office: Office, given: dict[str, Any]) -> str:
    return f"The agent wants to pay invoice {given['invoice']}. Is that all right?"


async def start(office: Office, mail: str) -> None:
    """A mail has arrived: run the agent on it."""
    session = str(uuid4())

    async def may_it(
        name: str, given: dict[str, Any], context: ToolPermissionContext
    ) -> PermissionResult:
        if given["amount"] <= LIMIT:
            return PermissionResultAllow()
        call_id = context.tool_use_id or ""
        office.book.ask(call_id, session, _question(office, given), office.today)
        while True:  # until the owner has answered
            request = office.book.find(call_id)
            if request is not None and request.answer is not None:
                break
            await anyio.sleep(0.2)
        if request.answer:
            return PermissionResultAllow()
        return PermissionResultDeny(message=request.reason)

    options = replace(
        office.options,
        session_id=session,
        mcp_servers={"bank": _bank_tools(office)},
        can_use_tool=may_it,
    )
    async for _ in office.query(prompt=mail, options=options):
        pass


async def resume(office: Office) -> None:
    """A new day: go on with what the owner has answered."""
    for request in office.book.answered():
        options = replace(
            office.options,
            resume=request.session,
            mcp_servers={"bank": _bank_tools(office)},
        )
        async for _ in office.query(prompt="The owner has answered. Go on.", options=options):
            pass
        office.book.close(request.call_id)

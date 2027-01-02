"""The agent's six tools, in an MCP server that runs inside this process."""

from __future__ import annotations

from typing import Any

from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool

from skills_that_load.desk import Action, HelpDesk, NotPossible

LIST = "mcp__desk__list_tickets"
READ = "mcp__desk__read_ticket"
REFUND = "mcp__desk__refund"
VOUCHER = "mcp__desk__send_voucher"
REPLY = "mcp__desk__reply"
HAND_OVER = "mcp__desk__hand_over"
CLOSING = (REFUND, VOUCHER, REPLY, HAND_OVER)
ALL_TOOLS = (LIST, READ, *CLOSING)

Result = dict[str, Any]


def _text(text: str, *, is_error: bool = False) -> Result:
    return {"content": [{"type": "text", "text": text}], "is_error": is_error}


def desk_server(desk: HelpDesk) -> McpSdkServerConfig:
    async def act(action: Action) -> Result:
        try:
            await desk.act(action)
        except NotPossible as exc:
            return _text(str(exc), is_error=True)
        return _text(f"Ticket {action.ticket}: done.")

    @tool("list_tickets", "List the numbers of all open tickets.", {})
    async def list_tickets(_: dict[str, Any]) -> Result:
        return _text("\n".join(map(str, desk.open_tickets())) or "(none)")

    @tool("read_ticket", "Show what the customer wrote, and the order.", {"ticket": int})
    async def read_ticket(given: dict[str, Any]) -> Result:
        try:
            return _text(await desk.read(given["ticket"]))
        except NotPossible as exc:
            return _text(str(exc), is_error=True)

    @tool(
        "refund",
        "Pay money back to the customer and close the ticket.",
        {"ticket": int, "amount_usd": int},
    )
    async def refund(given: dict[str, Any]) -> Result:
        return await act(Action(given["ticket"], "refund", given["amount_usd"]))

    @tool(
        "send_voucher",
        "Send the customer a voucher and close the ticket.",
        {"ticket": int, "amount_usd": int},
    )
    async def send_voucher(given: dict[str, Any]) -> Result:
        return await act(Action(given["ticket"], "voucher", given["amount_usd"]))

    @tool("reply", "Answer the customer and close the ticket.", {"ticket": int, "text": str})
    async def reply(given: dict[str, Any]) -> Result:
        return await act(Action(given["ticket"], "reply", text=given["text"]))

    @tool("hand_over", "Give the ticket to a person, and say why.", {"ticket": int, "reason": str})
    async def hand_over(given: dict[str, Any]) -> Result:
        return await act(Action(given["ticket"], "hand_over", text=given["reason"]))

    return create_sdk_mcp_server(
        "desk", tools=[list_tickets, read_ticket, refund, send_voucher, reply, hand_over]
    )

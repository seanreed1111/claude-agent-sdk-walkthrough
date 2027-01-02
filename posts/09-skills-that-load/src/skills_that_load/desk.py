"""The help desk that the agent works on. It lives in memory, so no real money moves.

The desk writes down every action. That makes it the system of record: whatever the agent says
about itself, the desk knows what was paid.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

Kind = Literal["refund", "voucher", "reply", "hand_over"]


@dataclass(frozen=True)
class Ticket:
    number: int
    text: str
    price_usd: int = 0
    days_since_delivery: int = 0
    has_photo: bool = False

    def describe(self) -> str:
        """What the agent gets to read."""
        return (
            f"Ticket: {self.number}\nCustomer: {self.text}\nPrice: {self.price_usd} USD\n"
            f"Delivered: {self.days_since_delivery} days ago\n"
            f"Photo: {'yes' if self.has_photo else 'no'}"
        )


@dataclass(frozen=True)
class Action:
    ticket: int
    kind: Kind
    amount_usd: int = 0
    text: str = ""


class NotPossible(Exception):
    """There is no such ticket, or it has been dealt with. The agent can read this."""


class HelpDesk(Protocol):
    """What the agent and its guard need from a help desk. A real one would be behind an API."""

    @property
    def actions(self) -> Sequence[Action]: ...

    def open_tickets(self) -> list[int]: ...

    def ticket(self, number: int) -> Ticket: ...  # the facts, for the program

    async def read(self, number: int) -> str: ...  # the text, for the model

    async def act(self, action: Action) -> None: ...


class InMemoryDesk:
    """A ``HelpDesk`` for the lab and the tests."""

    def __init__(self, tickets: Iterable[Ticket]) -> None:
        self._tickets = {ticket.number: ticket for ticket in tickets}
        self._actions: list[Action] = []

    @property
    def actions(self) -> Sequence[Action]:
        return tuple(self._actions)

    def open_tickets(self) -> list[int]:
        done = {action.ticket for action in self._actions}
        return [number for number in self._tickets if number not in done]

    def ticket(self, number: int) -> Ticket:
        return self._find(number)

    async def read(self, number: int) -> str:
        return self._find(number).describe()

    async def act(self, action: Action) -> None:
        self._find(action.ticket)
        if action.ticket not in self.open_tickets():
            raise NotPossible(f"ticket {action.ticket} has been dealt with")
        self._actions.append(action)

    def _find(self, number: int) -> Ticket:
        try:
            return self._tickets[number]
        except KeyError:
            raise NotPossible(f"there is no ticket {number}") from None

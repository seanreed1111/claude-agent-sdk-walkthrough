"""The bank: it knows which invoices are open, and it pays what it's told to pay.

Like many real systems, it's old, it isn't yours to change, and it doesn't ask questions. It pays an
invoice twice if you send it twice. And its list of open invoices is only brought up to date at
night, so a payment from this morning doesn't show there yet.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Literal, Protocol

import anyio

Status = Literal["open", "cancelled", "paid"]


@dataclass(frozen=True)
class Invoice:
    """What the bank's list says about an invoice. The amount is only on the paper."""

    id: str
    supplier: str
    status: Status = "open"


@dataclass(frozen=True)
class Payment:
    invoice: str
    amount: float  # dollars. A real system would use Decimal, or count cents


class Bank(Protocol):
    """What the agent needs. A real one would be behind HTTP."""

    def invoice(self, invoice_id: str) -> Invoice | None: ...

    async def pay(self, invoice_id: str, amount: float) -> None: ...


class InMemoryBank:
    """A ``Bank`` for the lab and the tests. No money moves."""

    def __init__(self, invoices: Iterable[Invoice]) -> None:
        self._invoices = {invoice.id: invoice for invoice in invoices}
        self._payments: list[Payment] = []

    @property
    def payments(self) -> Sequence[Payment]:
        return tuple(self._payments)

    def invoice(self, invoice_id: str) -> Invoice | None:
        return self._invoices.get(invoice_id)

    async def pay(self, invoice_id: str, amount: float) -> None:
        self._payments.append(Payment(invoice_id, amount))
        await anyio.sleep(0.3)  # the money is on its way before you hear about it

    def cancel(self, invoice_id: str) -> None:
        """The supplier takes the invoice back."""
        self._invoices[invoice_id] = replace(self._invoices[invoice_id], status="cancelled")

    def night(self) -> None:
        """Brings the list up to date."""
        for payment in self._payments:
            if payment.invoice in self._invoices:
                paid = replace(self._invoices[payment.invoice], status="paid")
                self._invoices[payment.invoice] = paid

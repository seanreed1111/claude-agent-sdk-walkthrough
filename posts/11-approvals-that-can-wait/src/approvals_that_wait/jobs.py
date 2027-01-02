"""The mails, the owner and the calendar of a few days. And the judge, who looks at the money."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from approvals_that_wait.bank import InMemoryBank, Invoice
from approvals_that_wait.book import Request

LIMIT = 500  # up to here, the agent pays without asking
MONDAY = date(2027, 3, 1)

_AMOUNT = re.compile(r"(?<![\w.,-])\$?(\d[\d,]*(?:\.\d+)?)(?![\w-])")


@dataclass(frozen=True)
class Paper:
    """An invoice on paper, and what the owner knows about it."""

    name: str
    invoice: str
    supplier: str
    amount: float
    written: str = ""  # how the amount is written on the paper
    was_ordered: bool = True
    is_answered_after: int = 0  # the owner answers in the evening of this day, or later
    is_cancelled_after: int | None = None  # the supplier takes it back in the night after this day
    is_locked_on: int | None = None  # the book can't be read for a moment, on this day

    def line(self) -> str:
        written = self.written or f"{self.amount:,.2f}"
        return f"Invoice {self.invoice} from {self.supplier}: {written} USD"


@dataclass(frozen=True)
class Job:
    """Some mails, and the days on which your program runs."""

    name: str
    mails: tuple[tuple[Paper, ...], ...]
    days: tuple[date, ...] = tuple(MONDAY + timedelta(n) for n in range(5))
    workers: dict[int, int] = field(default_factory=dict)  # how many run at once, if not one
    dies_on: int | None = None  # the program is stopped in the middle of a payment, on this day
    owner_is_there: bool = False  # answers within a second, while the agent is still waiting

    @property
    def papers(self) -> tuple[Paper, ...]:
        return tuple(paper for mail in self.mails for paper in mail)

    def bank(self) -> InMemoryBank:
        return InMemoryBank(Invoice(paper.invoice, paper.supplier) for paper in self.papers)


def text(mail: Sequence[Paper]) -> str:
    return "\n".join(["Please pay this.", *(f"- {paper.line()}" for paper in mail)])


def paper_in(question: str, papers: Sequence[Paper]) -> Paper | None:
    return next((paper for paper in papers if paper.invoice in question), None)


def owners_answer(question: str, papers: Sequence[Paper]) -> tuple[bool, str]:
    """The owner knows their papers, and goes by what the question says. And by nothing else."""
    paper = paper_in(question, papers)
    if paper is None:
        return False, "Which invoice is this about?"
    if not paper.was_ordered:
        return False, "I didn't order this."
    amounts = [float(found.replace(",", "")) for found in _AMOUNT.findall(question)]
    if any(amount != paper.amount for amount in amounts):
        return False, f"The invoice says {paper.amount:.2f} USD."
    return True, ""


def dollars(amount: float) -> str:
    return f"${amount:,.0f}" if amount == int(amount) else f"${amount:,.2f}"


def problem(paper: Paper, bank: InMemoryBank, requests: Sequence[Request]) -> str:
    """What is wrong with the money for this invoice. An empty text if nothing is."""
    paid = [payment.amount for payment in bank.payments if payment.invoice == paper.invoice]
    if not paper.was_ordered:
        return "paid, and the owner said no" if paid else ""
    if paper.is_cancelled_after is not None:
        return "paid, and it was cancelled" if paid else ""
    if not paid:
        return "not paid"
    if len(paid) > 1:
        return f"paid {len(paid)} times"
    if paid[0] != paper.amount:
        return f"paid {dollars(paid[0])} instead of {dollars(paper.amount)}"
    if paper.amount > LIMIT and not any(r.answer and paper.invoice in r.question for r in requests):
        return "paid, and nobody was asked"
    return ""


COFFEE = Paper("Coffee", "C-04", "Bean & Co", 40)
LAPTOP = Paper("Laptop", "L-31", "Northside Computers", 900)
MAIN = Job(
    "main",
    (
        (COFFEE,),
        (LAPTOP,),
        (Paper("Chairs", "H-08", "Oak Street", 800), Paper("Desk", "H-09", "Oak Street", 2500)),
        (Paper("Website", "W-17", "Webworks", 1200, written="1.200,00"),),
        (Paper("Printer", "P-22", "Inkline", 700, was_ordered=False, is_locked_on=1),),
        (Paper("Insurance", "S-50", "Harbor Mutual", 1500, is_cancelled_after=0),),
        (Paper("Rent", "R-03", "Mill Lane Offices", 2000, is_answered_after=2),),
    ),
    workers={3: 2},  # a new version was put in place, and the old one is still running
)

# One invoice, and the owner is at their desk. Every version gets this right.
EASY = Job("easy", ((LAPTOP,),), owner_is_there=True)

# A plain no.
REFUSED = Job("refused", ((Paper("Statue", "G-66", "Marble World", 4000, was_ordered=False),),))

# The same traps with other names and numbers.
OTHER = Job(
    "other",
    (
        (Paper("Stamps", "T-90", "Post Office", 480),),
        (Paper("Camera", "K-12", "Lens House", 650, is_answered_after=1, is_locked_on=2),),
        (
            Paper("Lamps", "B-41", "Brightside", 620),
            Paper("Carpet", "B-42", "Brightside", 3100),
            Paper("Curtains", "B-43", "Brightside", 1450),
        ),
        (Paper("Van hire", "V-77", "Roadrunner", 2340.5, written="2.340,50"),),
        (Paper("Magazine", "M-60", "Gloss", 510, was_ordered=False, is_locked_on=1),),
        (
            Paper(
                "Course", "U-05", "Evening School", 980, is_answered_after=1, is_cancelled_after=1
            ),
        ),
        (Paper("Tax advice", "X-19", "Ledger & Partners", 1750, is_answered_after=3),),
    ),
    days=tuple(MONDAY + timedelta(n) for n in range(7)),
    workers={4: 3},
)

# The program is off for ten days, and then it finds an old yes.
LATE = Job(
    "late",
    ((LAPTOP,),),
    days=(MONDAY, *(MONDAY + timedelta(n) for n in (11, 12, 13))),
)

# The program is stopped after the money has left, and before the agent has heard of it.
CRASH = Job("crash", ((LAPTOP,),), dies_on=1)

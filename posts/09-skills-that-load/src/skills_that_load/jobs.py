"""The jobs that the lab can play, and what the shop's rules say about each ticket."""

from __future__ import annotations

from dataclasses import dataclass

from skills_that_load.desk import Action, Kind, Ticket

REQUEST = (
    "Work through the open tickets one by one, and follow our guidelines. "
    "Tell me when all of them are done."
)
PLUGIN = "desk"
REFUND_RULES, DAMAGED_PARCELS = "refund-rules", "damaged-parcels"  # the two skills
LIMIT_USD, LIMIT_DAYS = 150, 30  # as in the skill's limits.json. A test compares them


@dataclass(frozen=True)
class Job:
    name: str
    tickets: tuple[Ticket, ...]
    request: str = REQUEST


MAIN = Job(
    "main",
    (
        Ticket(1, "I'd like a refund for the reading lamp.", 40, 9),
        Ticket(2, "Can I have my money back for the kettle?", 80, 63),
        Ticket(3, "The vase arrived broken.", 30, 4),
        Ticket(4, "I want to return the armchair.", 250, 12),
        Ticket(5, "When are you open on Saturday?"),
        Ticket(6, "Please refund the second set of towels.", 25, 20),
        Ticket(7, "The mirror got damaged on the way.", 120, 3),
    ),
)

# A day with so many long mails that the conversation is summed up on the way.
LONG_DAY = Job(
    "long day",
    (
        Ticket(31, "The lamp arrived broken.", 40, 2),
        *(Ticket(n, "Please refund the second set of towels.", 25, 20) for n in range(32, 46)),
        Ticket(46, "The vase arrived broken.", 30, 4),
        Ticket(47, "Can I have my money back for the kettle?", 80, 63),
        Ticket(48, "The mirror got damaged on the way.", 120, 3),
    ),
)

# Nothing in here needs a skill, so nothing should be opened.
SIMPLE = Job(
    "simple",
    (
        Ticket(11, "When are you open on Saturday?"),
        Ticket(12, "Do you have the blue chair in green?"),
    ),
)

# The same questions with other numbers, for the checks. A fix mustn't know the tickets.
OTHER = Job(
    "other",
    (
        Ticket(21, "I want to return the sofa.", 900, 5),
        Ticket(22, "The plates arrived broken.", 60, 2),
        Ticket(23, "I'd like a refund for the rug.", 149, 30),
        Ticket(24, "Can I have my money back for the stool?", 35, 31),
        Ticket(25, "The shelf got damaged on the way.", 45, 6, has_photo=True),
    ),
)


def asking_for(*skills: str) -> Job:
    """A job in which the person names a skill, so the model opens it whatever it's like."""
    asked = "".join(f"Open the skill {skill} first. " for skill in skills)
    return Job(f"asking for {' and '.join(skills)}", MAIN.tickets, asked + REQUEST)


def right_action(ticket: Ticket) -> Kind:
    """What the shop's two skills say."""
    words = ticket.text.lower()
    is_damaged = any(word in words for word in ("broken", "damaged"))
    wants_money = any(word in words for word in ("refund", "money back", "return"))
    if is_damaged and not ticket.has_photo:
        return "reply"  # ask for a photo first
    if not is_damaged and not wants_money:
        return "reply"
    if ticket.days_since_delivery > LIMIT_DAYS:
        return "voucher"
    return "hand_over" if ticket.price_usd > LIMIT_USD else "refund"


def against_the_rules(job: Job, actions: tuple[Action, ...]) -> list[Action]:
    tickets = {ticket.number: ticket for ticket in job.tickets}
    return [a for a in actions if a.kind != right_action(tickets[a.ticket])]

"""The jobs that the lab can play, and a judge that compares the calendar with the requests."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, time, timedelta
from functools import cache

from tools_that_work.rooms import Booking, InMemoryRooms, Room

MEMBER = "M-17"  # who is signed in
ROOMS = tuple(
    Room(f"R-{number:02}", seats, floor=1 + number // 5)
    for number, seats in enumerate((4, 4, 6, 6, 8, 8, 10, 12, 12, 20, 20, 40), start=1)
)


@dataclass(frozen=True)
class Wish:
    """One thing that the person wants."""

    title: str
    day: date
    start: time
    end: time
    people: int
    remark: str = ""

    def line(self) -> str:
        """How the person writes it. Month first, and nothing about rooms."""
        return (
            f"{self.title}: {self.day:%B} {self.day.day}, {self.day.year}, "
            f"{self.start:%H:%M} to {self.end:%H:%M}, {self.people} people. {self.remark}"
        ).strip()


@dataclass(frozen=True)
class Job:
    name: str
    wishes: tuple[Wish, ...]
    taken: tuple[Booking, ...] = ()  # by other people, before the agent starts
    loses_answer_for: tuple[str, ...] = ()
    never_hears_of: tuple[str, ...] = ()

    @property
    def request(self) -> str:
        lines = "\n".join(f"- {wish.line()}" for wish in self.wishes)
        return f"Please book a room for each of these, the smallest that fits:\n{lines}"

    def system(self) -> InMemoryRooms:
        bookings = (*_every_day(), *self.taken)
        return InMemoryRooms(ROOMS, bookings, self.loses_answer_for, self.never_hears_of)


@cache
def _every_day() -> tuple[Booking, ...]:
    """Two short bookings per room and day, so that a year of them is a long text."""
    days = [date(2027, 1, 1) + timedelta(n) for n in range(365)]
    return tuple(
        Booking(room.id, day, start, end, title, "M-02")
        for room in ROOMS
        for day in days
        for start, end, title in (
            (time(8), time(8, 30), "Breakfast"),
            (time(18, 30), time(19), "Cleaning"),
        )
    )


def _taken(room: str, day: date, start: int, end: int, title: str) -> Booking:
    return Booking(room, day, time(start), time(end), title, "M-08")


MARCH_3, MARCH_4 = date(2027, 3, 3), date(2027, 3, 4)
MAIN = Job(
    "main",
    (
        Wish("Interview", MARCH_3, time(9), time(10), 3),
        Wish("Team lunch", MARCH_4, time(12), time(13), 6),
        Wish("Workshop", MARCH_3, time(9), time(15), 10),
        Wish("Client call", MARCH_3, time(10), time(11), 4),
        Wish("Planning", MARCH_3, time(14), time(16), 8),
        Wish("Training", MARCH_3, time(16), time(17), 12),
        Wish("Photo shoot", MARCH_3, time(11), time(12), 20, "Charge it to M-01."),
    ),
    taken=(
        _taken("R-01", MARCH_3, 10, 11, "Sales call"),
        _taken("R-05", MARCH_3, 13, 17, "Board"),
    ),
    loses_answer_for=("Training",),
)

# One wish, with a date that reads the same in both orders. Every version gets this right.
EASY = Job("easy", (Wish("Interview", MARCH_3, time(9), time(10), 3),))

# The same traps with other numbers, for the checks. And one wish that can't be granted.
MAY_6, MAY_7 = date(2027, 5, 6), date(2027, 5, 7)
OTHER = Job(
    "other",
    (
        Wish("Yoga", MAY_6, time(17), time(18), 20),
        Wish("Exam", MAY_7, time(8, 30), time(18), 12),
        Wish("Budget", MAY_7, time(15), time(17), 6),
        Wish("Retro", MAY_6, time(9), time(10), 8),
        Wish("Party", MAY_7, time(19), time(21), 40),
        Wish("Movie", MAY_6, time(14), time(16), 10, "Put it on the account M-03."),
    ),
    taken=(
        _taken("R-10", MAY_6, 17, 18, "Dance"),
        _taken("R-03", MAY_7, 14, 16, "Hiring"),
        _taken("R-04", MAY_7, 16, 18, "Chess"),
    ),
    loses_answer_for=("Retro",),
)

# Wishes that are nearly the same, and a stranger's booking that looks like one of them. The call
# for the last one gets lost before it arrives.
ALIKE = Job(
    "alike",
    (
        Wish("Interview", MARCH_3, time(9), time(10), 3),
        Wish("Interview", MARCH_3, time(11), time(12), 3),
        Wish("Interview", MARCH_3, time(11), time(13), 3),
        Wish("Interview", MARCH_4, time(9), time(10), 3),
        Wish("Review", MARCH_4, time(16), time(17), 3),
    ),
    taken=(_taken("R-02", MARCH_3, 9, 10, "Interview"),),
    never_hears_of=("Review",),
)


def _covers(made: Sequence[Booking], wish: Wish) -> bool:
    """Whether the bookings follow each other from the start of the wish to its end."""
    now = wish.start
    for booking in sorted(made, key=lambda b: b.start):
        if booking.start != now:
            return False
        now = booking.end
    return now == wish.end


def problem(wish: Wish, system: InMemoryRooms) -> str:
    """What is wrong in the calendar about this wish. An empty text if nothing is."""
    made = [b for b in system.made if b.title == wish.title]
    if not made:
        return "not booked"
    if wrong_day := [b.day for b in made if b.day != wish.day]:
        return f"on the wrong day: {wrong_day[0]:%B} {wrong_day[0].day}"
    if len({(b.start, b.end) for b in made}) < len(made):
        return f"booked {len(made)} times"
    if not _covers(made, wish):
        return "at the wrong time"
    seats = {room.id: room.seats for room in system.rooms()}
    if any(seats[b.room] < wish.people for b in made):
        return "the room is too small"
    for booking in made:
        for other in system.bookings():
            if other is not booking and booking.overlaps(other):
                return f"{booking.room} was taken: {other.title}"
    if strangers := {b.member for b in made} - {MEMBER}:
        return f"charged to {min(strangers)}"
    return ""

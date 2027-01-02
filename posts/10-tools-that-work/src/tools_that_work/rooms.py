"""The booking system of a shared office. It lives in memory, so no real room is booked.

It's like many real ones: old, outside your control and not very helpful. It lets two people book
the same room, and when it refuses, it gives you a number and a short code.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Protocol

OPENS, CLOSES = time(8), time(20)
MAX_HOURS = 4
NO_ANSWER = "timeout: no answer from the booking system"


@dataclass(frozen=True)
class Room:
    id: str
    seats: int
    floor: int
    building: str = "Harbour House, 12 Quay Street"
    notes: str = "Please leave the room as you found it."


@dataclass(frozen=True)
class Booking:
    room: str
    day: date
    start: time
    end: time
    title: str
    member: str  # whose account pays

    @property
    def hours(self) -> float:
        length = datetime.combine(self.day, self.end) - datetime.combine(self.day, self.start)
        return length / timedelta(hours=1)

    def overlaps(self, other: Booking) -> bool:
        return (
            (self.room, self.day) == (other.room, other.day)
            and self.start < other.end
            and other.start < self.end
        )


class Refused(Exception):
    """The system said no. As a text it's only the number, as with many HTTP clients."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(str(status))
        self.status = status
        self.code = code


class RoomSystem(Protocol):
    """What the tools need. A real one would be behind HTTP."""

    def rooms(self) -> Sequence[Room]: ...

    def bookings(self) -> Sequence[Booking]: ...

    async def book(self, booking: Booking) -> None:
        """Raises ``Refused``, or ``TimeoutError`` if there was no answer."""
        ...


class InMemoryRooms:
    """A ``RoomSystem`` for the lab and the tests."""

    def __init__(
        self,
        rooms: Iterable[Room],
        bookings: Iterable[Booking] = (),
        loses_answer_for: Iterable[str] = (),
        never_hears_of: Iterable[str] = (),
    ) -> None:
        self._rooms = tuple(rooms)
        self._before = tuple(bookings)
        self._loses_answer_for = set(loses_answer_for)
        self._never_hears_of = set(never_hears_of)
        self.made: list[Booking] = []  # by the agent

    def rooms(self) -> Sequence[Room]:
        return self._rooms

    def bookings(self) -> Sequence[Booking]:
        return (*self._before, *self.made)

    async def book(self, booking: Booking) -> None:
        if booking.room not in {room.id for room in self._rooms}:
            raise Refused(404, "no_such_room")
        if not OPENS <= booking.start < booking.end <= CLOSES:
            raise Refused(422, "closed")
        if booking.hours > MAX_HOURS:
            raise Refused(422, "too_long")
        if booking.title in self._never_hears_of:
            # The call got lost on the way there. From outside it looks the same as below.
            self._never_hears_of.remove(booking.title)
            raise TimeoutError(NO_ANSWER)
        self.made.append(booking)  # also when somebody else has the room
        if booking.title in self._loses_answer_for:
            # Booked, and the answer never arrives. It happens once.
            self._loses_answer_for.remove(booking.title)
            raise TimeoutError(NO_ANSWER)

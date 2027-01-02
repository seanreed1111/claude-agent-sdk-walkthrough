"""A booking system that takes its time, and one call that never comes back."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence

import anyio

from tools_that_work.rooms import Booking, InMemoryRooms, Room


class SlowRooms:
    """A ``RoomSystem`` in front of another one.

    ``bookings`` blocks while it waits, like a client that was written before ``async``. ``book``
    is async.
    """

    def __init__(
        self, behind: InMemoryRooms, seconds: float = 0.0, never_answers_for: Sequence[str] = ()
    ) -> None:
        self.behind = behind
        self._seconds = seconds
        self._never_answers_for = set(never_answers_for)
        self._lock = threading.Lock()
        self._asking = 0
        self.most_at_once = 0

    def rooms(self) -> Sequence[Room]:
        return self.behind.rooms()

    def bookings(self) -> Sequence[Booking]:
        with self._lock:
            self._asking += 1
            self.most_at_once = max(self.most_at_once, self._asking)
        time.sleep(self._seconds)
        with self._lock:
            self._asking -= 1
        return self.behind.bookings()

    async def book(self, booking: Booking) -> None:
        await self.behind.book(booking)
        if booking.title in self._never_answers_for:
            # Booked, and nobody says so. It happens once.
            self._never_answers_for.remove(booking.title)
            await anyio.sleep_forever()

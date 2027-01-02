"""A booking system that takes its time, and bookings whose answer is late or never comes."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Sequence

from tools_that_work.rooms import Booking, InMemoryRooms, Room


class SlowRooms:
    """A ``RoomSystem`` in front of another one.

    ``bookings`` blocks while it waits, like a client that was written before ``async``. ``book``
    is async. Once it's called, the request is on its way, and cancelling the call doesn't bring it
    back.
    """

    def __init__(
        self,
        behind: InMemoryRooms,
        seconds: float = 0.0,
        *,
        books_after: float = 0.0,
        never_answers: bool = False,
    ) -> None:
        self.behind = behind
        self._seconds = seconds
        self._books_after = books_after
        self._never_answers = never_answers  # the first time
        self._lock = threading.Lock()
        self._asking = 0
        self.most_at_once = 0
        self._requests: set[asyncio.Task[None]] = set()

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
        loses_answer, self._never_answers = self._never_answers, False
        request = asyncio.create_task(self._arrives(booking))
        self._requests.add(request)
        await asyncio.shield(request)
        if loses_answer:
            await asyncio.Event().wait()  # booked, and nobody says so

    async def _arrives(self, booking: Booking) -> None:
        await asyncio.sleep(self._books_after)
        await self.behind.book(booking)

    async def settle(self) -> None:
        """Waits until everything that was sent has arrived."""
        await asyncio.gather(*self._requests, return_exceptions=True)

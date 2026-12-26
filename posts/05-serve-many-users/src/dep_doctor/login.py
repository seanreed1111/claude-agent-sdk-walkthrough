"""Who is asking? A stand-in: replace ``DemoLogin`` before real people use this."""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from typing import Protocol

from pydantic import SecretStr

from dep_doctor.models import UserId


class Login(Protocol):
    """Turns the token of a request into a user, or ``None``."""

    async def user(self, token: str) -> UserId | None: ...


class DemoLogin:
    """NOT a real login: fixed tokens from the settings, with no expiry and no way to revoke."""

    def __init__(self, tokens: Mapping[UserId, SecretStr]) -> None:
        self._tokens = {user: t.get_secret_value().encode() for user, t in tokens.items()}

    async def user(self, token: str) -> UserId | None:
        given = token.encode()
        found = None
        for user, expected in self._tokens.items():  # every token, so timing says nothing
            if secrets.compare_digest(given, expected):
                found = user
        return found

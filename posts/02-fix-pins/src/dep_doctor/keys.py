"""Where the Claude API key comes from.

The agent never reads the key from the environment itself. It asks an
``ApiKeyProvider``, so you can plug in a keyring, a secret manager, or a test fake.
"""

from __future__ import annotations

from typing import Protocol

from pydantic import SecretStr

from dep_doctor.config import Settings


class ApiKeyProvider(Protocol):
    """Supplies the Claude API key, or ``None`` to fall back to the CLI's own login."""

    def api_key(self) -> SecretStr | None: ...


class SettingsKeyProvider:
    """Default provider: the key from ``Settings`` (``ANTHROPIC_API_KEY`` or ``.env``)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def api_key(self) -> SecretStr | None:
        return self._settings.anthropic_api_key


class StaticKeyProvider:
    """A key you already hold, for example one fetched from a secret manager."""

    def __init__(self, key: SecretStr) -> None:
        self._key = key

    def api_key(self) -> SecretStr | None:
        return self._key

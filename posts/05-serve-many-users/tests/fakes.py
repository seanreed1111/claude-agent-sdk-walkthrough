"""Settings, look-ups and stores for offline tests."""

from __future__ import annotations

from typing import Any

from claude_agent_sdk import SessionKey, SessionStore, SessionStoreEntry
from pydantic import SecretStr

from dep_doctor.config import Settings
from dep_doctor.database import Database
from dep_doctor.models import UserId
from dep_doctor.osv import Advisory
from dep_doctor.pypi import PackageNotFound
from dep_doctor.transcripts import SqliteTranscripts

FAKE_KEY = SecretStr("sk-ant-api03-FAKEFAKEFAKE")
TOKENS = {"alice": "alice-FAKEFAKEFAKE", "bob": "bob-FAKEFAKEFAKE"}


def make_settings(**overrides: Any) -> Settings:
    """Settings built from keyword arguments only: no env vars, no .env file."""
    return Settings(_env_file=None, **overrides)


class FakeIndex:
    async def latest_version(self, name: str) -> str:
        if name != "requests":
            raise PackageNotFound(name)
        return "2.34.2"


class FakeAdvisories:
    async def query(self, package: str, version: str) -> list[Advisory]:
        return [Advisory(id="GHSA-j8r2-6x86-q33q")] if package == "requests" else []


class BrokenDisk(SqliteTranscripts):
    """Transcripts that can be told to fail."""

    def __init__(self, database: Database) -> None:
        super().__init__(database)
        self.is_full = False

    def for_user(self, user: UserId) -> SessionStore:
        store = super().for_user(user)
        append = store.append

        async def maybe_append(key: SessionKey, entries: list[SessionStoreEntry]) -> None:
            if self.is_full:
                raise OSError("no space left on device")
            await append(key, entries)

        store.append = maybe_append  # type: ignore[method-assign]
        return store

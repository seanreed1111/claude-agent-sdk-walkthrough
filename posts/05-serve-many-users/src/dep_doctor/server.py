"""Starts the service. The only place that reads configuration."""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI

from dep_doctor.api import create_app, default_parts
from dep_doctor.config import Settings
from dep_doctor.keys import ApiKeyProvider, SettingsKeyProvider


def build(settings: Settings, key_provider: ApiKeyProvider | None = None) -> FastAPI:
    key = (key_provider or SettingsKeyProvider(settings)).api_key()
    if key is None:
        raise SystemExit("dep-doctor: the server needs its own ANTHROPIC_API_KEY")
    if not settings.demo_tokens:
        raise SystemExit("dep-doctor: set DEP_DOCTOR_DEMO_TOKENS, or nobody can log in")
    return create_app(settings, key, default_parts(settings))


def app() -> FastAPI:
    """For several workers: ``uvicorn --factory dep_doctor.server:app --workers 2``."""
    return build(Settings())


def main() -> None:
    settings = Settings()
    uvicorn.run(
        build(settings),
        host=settings.host,
        port=settings.port,
        # Without a limit, uvicorn waits for open streams for ever.
        timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()

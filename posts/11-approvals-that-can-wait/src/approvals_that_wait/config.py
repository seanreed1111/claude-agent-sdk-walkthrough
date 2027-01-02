"""All configuration, read once at startup.

Nothing else in the package reads environment variables. The lab needs none of this: these
settings are for running the finished agent with the real model.
"""

from __future__ import annotations

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MODEL = "claude-sonnet-5-5"


class Settings(BaseSettings):
    """Typed config from ``APPROVALS_THAT_WAIT_*`` env vars and an optional ``.env`` file."""

    model_config = SettingsConfigDict(
        env_prefix="APPROVALS_THAT_WAIT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    anthropic_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ANTHROPIC_API_KEY",
        description="Claude API key. Optional: without it the bundled CLI uses its own login.",
    )
    model: str = Field(default=DEFAULT_MODEL, description="A full model name, never an alias.")
    max_turns: int = Field(default=60, ge=1, description="Turn limit for one run.")
    max_budget_usd: float = Field(
        default=1.00,
        gt=0,
        description="Spending cap for one run, in US dollars. Checked after each response.",
    )
    tests_use_live_api: bool = Field(
        default=False, description="Run tests marked `live` against the real API."
    )

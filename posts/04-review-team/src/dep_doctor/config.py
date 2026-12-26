"""All configuration, read once at startup.

Nothing else in the package reads environment variables. ``cli.main()`` builds one
``Settings`` and passes it down; tests build their own with keyword arguments.
"""

from __future__ import annotations

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MODEL = "claude-sonnet-5-5"


class Settings(BaseSettings):
    """Typed config from ``DEP_DOCTOR_*`` env vars and an optional ``.env`` file."""

    model_config = SettingsConfigDict(
        env_prefix="DEP_DOCTOR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    anthropic_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="ANTHROPIC_API_KEY",
        description="Claude API key. Optional: without it the bundled CLI uses its own login.",
    )
    model: str = Field(default=DEFAULT_MODEL, description="Claude model id for the supervisor.")
    specialist_model: str = Field(
        default=DEFAULT_MODEL, description="Claude model id for the specialists."
    )
    max_turns: int = Field(
        default=12,
        ge=1,
        description="Turn limit for the supervisor. Its subagents' turns don't count.",
    )
    specialist_max_turns: int = Field(
        default=12, ge=1, description="Turn limit for one specialist on one task."
    )
    max_tries: int = Field(
        default=3, ge=1, description="How often one agent may hand in its answer before it's over."
    )
    specialist_max_budget_usd: float = Field(
        default=0.25, gt=0, description="Spending limit for one specialist that has its own run."
    )
    specialist_timeout_seconds: float = Field(
        default=300, gt=0, description="Time limit for one specialist that has its own run."
    )
    max_parallel: int = Field(
        default=4, ge=1, description="How many specialists with their own run work at once."
    )
    max_budget_usd: float = Field(
        default=1.00, gt=0, description="A review stops once it has spent this much, in US dollars."
    )
    tests_use_live_api: bool = Field(
        default=False, description="Run tests marked `live` against the real API."
    )

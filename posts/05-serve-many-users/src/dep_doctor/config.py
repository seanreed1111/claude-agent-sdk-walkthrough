"""All configuration, read once at startup.

Nothing else in the package reads environment variables. ``server.py`` builds one
``Settings`` and passes it down; tests build their own with keyword arguments.
"""

from __future__ import annotations

from pathlib import Path
from typing import Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from dep_doctor.models import UserId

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
        description="Claude API key. The server needs one: it never uses anybody's own login.",
    )
    model: str = Field(default=DEFAULT_MODEL, description="Claude model id for the agent.")

    # One message.
    max_turns: int = Field(default=12, ge=1, description="Agent loop turns for one message.")
    max_budget_usd: float = Field(
        default=0.25, gt=0, description="End a message's run once it has spent this much."
    )
    turn_timeout_seconds: float = Field(
        default=120, gt=0, description="Stop a message's run after this long."
    )
    # One user, and the whole server.
    daily_budget_usd: float = Field(
        default=1.00, gt=0, description="What one user may spend in 24 hours."
    )
    max_parallel_per_user: int = Field(
        default=2, ge=1, description="Messages one user may have in progress."
    )
    max_parallel: int = Field(
        default=4, ge=1, description="Messages in progress for everybody together."
    )

    workspaces_dir: Path = Field(
        default=Path("examples/workspaces"),
        description="One folder per user, holding that user's projects.",
    )
    database_path: Path = Field(
        default=Path("dep-doctor.db"), description="SQLite file. Must be on a local disk."
    )
    host: str = Field(default="127.0.0.1", description="Address to listen on.")
    port: int = Field(default=8000, ge=0, le=65535, description="Port to listen on.")
    demo_tokens: dict[UserId, SecretStr] = Field(
        default_factory=dict,
        description='Stand-in for a real login: {"alice": "her token", "bob": "his token"}.',
    )
    tests_use_live_api: bool = Field(
        default=False, description="Run tests marked `live` against the real API."
    )

    @field_validator("workspaces_dir", "database_path")
    @classmethod
    def _absolute(cls, path: Path) -> Path:
        return path.resolve()

    @field_validator("demo_tokens")
    @classmethod
    def _one_user_per_token(cls, tokens: dict[UserId, SecretStr]) -> dict[UserId, SecretStr]:
        values = [token.get_secret_value() for token in tokens.values()]
        if "" in values or len(set(values)) != len(values):
            raise ValueError("every user needs a token of their own")
        return tokens

    @model_validator(mode="after")
    def _limits_and_paths_make_sense(self) -> Self:
        if self.daily_budget_usd < self.max_budget_usd:
            raise ValueError("daily_budget_usd must cover at least one message (max_budget_usd)")
        if self.database_path.is_relative_to(self.workspaces_dir):
            raise ValueError("database_path must not be inside workspaces_dir, which agents read")
        return self

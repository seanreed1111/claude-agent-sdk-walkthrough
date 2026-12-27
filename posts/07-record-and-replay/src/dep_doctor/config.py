"""All configuration, read once at startup.

Nothing else in the package reads environment variables. ``cli.main()`` builds one
``Settings`` and passes it down; tests build their own with keyword arguments.
"""

from __future__ import annotations

from pathlib import Path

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
    model: str = Field(default=DEFAULT_MODEL, description="Claude model id for the agent.")
    reviewer_model: str = Field(
        default=DEFAULT_MODEL, description="Claude model id for the reviewer."
    )
    api_base_url: str = Field(
        default="https://api.anthropic.com", description="Where a fork sends its live requests."
    )
    records_runs: bool = Field(
        default=False, description="Keep a record of each run. It holds what the agent read."
    )
    runs_dir: Path = Field(
        default=Path("~/.local/state/dep-doctor/runs"),
        description="Where the records are kept. Never inside the project.",
    )
    delete_runs_after_days: int = Field(
        default=14, ge=1, description="Older records are deleted when a new one starts."
    )
    sends_telemetry: bool = Field(
        default=False, description="Also send OpenTelemetry traces to otlp_endpoint."
    )
    otlp_endpoint: str = Field(
        default="http://localhost:4318", description="An OpenTelemetry collector, over HTTP."
    )
    max_turns: int = Field(default=30, ge=1, description="Turn limit for the agent.")
    reviewer_max_turns: int = Field(default=12, ge=1, description="Turn limit for one review.")
    max_tries: int = Field(
        default=3,
        ge=1,
        description="How many bad reports, repeats, reminders or reviews are allowed, each.",
    )
    max_budget_usd: float = Field(
        default=1.00, gt=0, description="End the run once it has spent this many US dollars."
    )
    test_timeout_seconds: float = Field(
        default=300, gt=0, description="Time limit for one run of the project's tests."
    )
    test_env: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Extra environment variables for the project's tests, as JSON, such as a private "
            "index. They start from an almost empty environment."
        ),
    )
    tests_use_live_api: bool = Field(
        default=False, description="Run tests marked `live` against the real API."
    )
    tests_use_network: bool = Field(
        default=False, description="Run tests marked `network` against PyPI. Free, needs no key."
    )

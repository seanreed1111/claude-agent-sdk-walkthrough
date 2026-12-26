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
    model: str = Field(default=DEFAULT_MODEL, description="Claude model id for the agent.")
    max_turns: int = Field(default=12, ge=1, description="Hard cap on agent loop turns.")
    max_budget_usd: float = Field(
        default=0.50, gt=0, description="End the run once spend passes this many US dollars."
    )
    fix_max_turns: int = Field(
        default=30, ge=1, description="Hard cap on agent loop turns for `dep-doctor fix`."
    )
    fix_max_retries: int = Field(
        default=3, ge=0, description="How often failing tests send the fixing agent back to work."
    )
    fix_check_timeout_seconds: float = Field(
        default=300, gt=0, description="Time limit for one check during `dep-doctor fix`."
    )
    fix_check_env: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Extra environment variables for those checks, as JSON, such as a proxy or a "
            "private index. They start from an almost empty environment."
        ),
    )
    osv_uses_http: bool = Field(
        default=False,
        description="Reach the OSV MCP server over streamable HTTP instead of stdio.",
    )
    osv_http_url: str = Field(
        default="http://127.0.0.1:8765/mcp",
        description="Where `osv-mcp --http` listens; used only when osv_uses_http is true.",
    )
    tests_use_live_api: bool = Field(
        default=False, description="Run tests marked `live` against the real API."
    )
    tests_use_network: bool = Field(
        default=False, description="Run tests marked `network` against PyPI. Free, needs no key."
    )

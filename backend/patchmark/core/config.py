"""Environment-based configuration.

`Settings` holds nothing secret apart from connection URLs. Provider credentials
live in `ProviderSecrets`, which only the worker and `patchmark doctor` load, so
the web-facing process never holds them.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
_ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PATCHMARK_", env_file=_ENV_FILE, extra="ignore")

    database_url: str = "postgresql+psycopg://patchmark:patchmark@127.0.0.1:5433/patchmark"
    redis_url: str = "redis://127.0.0.1:6380/0"
    log_level: str = "INFO"
    log_format: str = Field(default="json", pattern="^(json|console)$")

    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    allowed_hosts: list[str] = ["127.0.0.1", "localhost"]

    # Runs
    max_runs_per_model: int = Field(default=50, ge=1)
    max_provider_attempts: int = Field(default=3, ge=1)
    max_sandbox_attempts: int = Field(default=3, ge=1)
    max_claims: int = Field(default=10, ge=1)
    retry_base_seconds: float = Field(default=2.0, gt=0)
    retry_max_seconds: float = Field(default=60.0, gt=0)
    default_max_output_tokens: int = Field(default=8192, ge=1)
    generation_timeout_seconds: int = Field(default=300, ge=1)
    lease_margin_seconds: int = Field(default=60, ge=5)

    # Recovery
    reconcile_interval_seconds: float = Field(default=15.0, gt=0)
    redispatch_after_seconds: int = Field(default=60, ge=1)
    status_interval_seconds: float = Field(default=20.0, gt=0)

    # Patches and artifacts
    max_patch_bytes: int = Field(default=200_000, ge=1)
    max_patch_files: int = Field(default=50, ge=1)
    max_response_bytes: int = Field(default=1_000_000, ge=1)

    # Sandbox. Tasks name an environment; only images listed here can ever run.
    sandbox_images: dict[str, str] = {"python-3.13": "patchmark-sandbox-python:3.13"}
    sandbox_max_output_bytes: int = Field(default=64_000, ge=1_000)
    sandbox_startup_grace_seconds: int = Field(default=20, ge=1)
    sandbox_pids_limit: int = Field(default=128, ge=16)
    sandbox_workspace_mb: int = Field(default=64, ge=8)

    benchmarks_dir: Path = REPO_ROOT / "benchmarks"
    # Built by `make dashboard`. The API works without it.
    dashboard_dir: Path = REPO_ROOT / "frontend" / "dist"


class ProviderSecrets(BaseSettings):
    """Provider credentials. Never log, persist, or return these values."""

    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")

    # Fields map to ANTHROPIC_API_KEY and OPENAI_API_KEY.
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()

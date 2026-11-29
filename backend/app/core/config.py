"""Application settings, read from environment variables only (see /.env.example)."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnv = Literal["local", "test", "production"]

DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me"  # noqa: S105 (rejected in production)
DEV_JOB_TOKEN = "dev-only-job-token"  # noqa: S105 (rejected in production)


def _normalise_postgres_url(url: str) -> str:
    """Accept the URL formats Supabase/Render hand out and force the psycopg 3 driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


class Settings(BaseSettings):
    # No env_file: docker compose / Render inject the environment explicitly.
    model_config = SettingsConfigDict(extra="ignore")

    app_env: AppEnv = "local"
    app_name: str = "VidyaLedger API"
    log_level: str = "INFO"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    # ---- database
    database_url: str = "postgresql+psycopg://vidyaledger:vidyaledger@localhost:5432/vidyaledger"
    database_url_direct: str | None = None

    # ---- auth (brief §7)
    jwt_secret: str = DEV_JWT_SECRET
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    # None = secure everywhere except plain-http local/test.
    cookie_secure: bool | None = None
    auth_rate_limit_per_minute: int = 30
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    # argon2id cost. Defaults are argon2-cffi's; tests lower them for speed.
    argon2_time_cost: int = 3
    argon2_memory_kib: int = 65536

    # ---- internal cron jobs (GitHub Actions -> X-Job-Token)
    job_token: str = DEV_JOB_TOKEN

    # ---- S3-compatible storage (RustFS locally, Supabase Storage in production)
    s3_endpoint_url: str | None = "http://localhost:9000"
    # Address browsers use for presigned URLs; defaults to s3_endpoint_url.
    s3_public_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key_id: str = "vidyaledger"
    s3_secret_access_key: str = "vidyaledger-secret"  # noqa: S105 (local default)
    s3_bucket_invoices: str = "invoices"
    s3_bucket_notices: str = "notices"

    # ---- Web Push (VAPID). Empty keys = push disabled; the in-app inbox still works.
    # Generate with: docker compose run --rm api python scripts/vapid_keys.py
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:admin@example.com"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalise_database_url(cls, value: object) -> object:
        return _normalise_postgres_url(value) if isinstance(value, str) else value

    @field_validator("database_url_direct", mode="before")
    @classmethod
    def _normalise_direct_url(cls, value: object) -> object:
        if isinstance(value, str):
            return _normalise_postgres_url(value) if value.strip() else None
        return value

    @model_validator(mode="after")
    def _production_secrets_are_set(self) -> "Settings":
        if self.app_env == "production":
            if self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32:
                raise ValueError("JWT_SECRET must be set to a random value of 32+ characters")
            if self.job_token == DEV_JOB_TOKEN or len(self.job_token) < 32:
                raise ValueError("JOB_TOKEN must be set to a random value of 32+ characters")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def secure_cookies(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.app_env == "production"

    @property
    def migrations_database_url(self) -> str:
        """Alembic uses the direct (non-pooled) connection when one is configured."""
        return self.database_url_direct or self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()

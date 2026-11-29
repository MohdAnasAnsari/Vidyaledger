"""Application settings, read from environment variables only (see /.env.example)."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnv = Literal["local", "test", "production"]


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

    database_url: str = "postgresql+psycopg://vidyaledger:vidyaledger@localhost:5432/vidyaledger"
    database_url_direct: str | None = None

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

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def migrations_database_url(self) -> str:
        """Alembic uses the direct (non-pooled) connection when one is configured."""
        return self.database_url_direct or self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()

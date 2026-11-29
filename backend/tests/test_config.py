import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgres://u:p@h:5432/d", "postgresql+psycopg://u:p@h:5432/d"),
        ("postgresql://u:p@h:6543/d", "postgresql+psycopg://u:p@h:6543/d"),
        ("postgresql+psycopg://u:p@h/d", "postgresql+psycopg://u:p@h/d"),
    ],
)
def test_database_url_is_normalised_to_psycopg(given: str, expected: str) -> None:
    assert Settings(database_url=given).database_url == expected


def test_direct_url_falls_back_to_pooled_url_when_blank() -> None:
    settings = Settings(database_url="postgresql://u:p@pooled/d", database_url_direct="  ")

    assert settings.database_url_direct is None
    assert settings.migrations_database_url == "postgresql+psycopg://u:p@pooled/d"


def test_direct_url_is_used_for_migrations_when_set() -> None:
    settings = Settings(
        database_url="postgresql://u:p@pooled:6543/d",
        database_url_direct="postgresql://u:p@direct:5432/d",
    )

    assert settings.migrations_database_url == "postgresql+psycopg://u:p@direct:5432/d"


def test_cors_origins_accept_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example, https://b.example")

    assert Settings().cors_origins == ["https://a.example", "https://b.example"]


PROD_SECRETS = {"jwt_secret": "j" * 40, "job_token": "k" * 40}


def test_production_refuses_default_secrets() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(app_env="production")
    with pytest.raises(ValueError, match="JOB_TOKEN"):
        Settings(app_env="production", jwt_secret="j" * 40)


def test_openapi_docs_are_disabled_in_production() -> None:
    with TestClient(create_app(Settings(app_env="production", **PROD_SECRETS))) as client:
        assert client.get("/api/docs").status_code == 404
        assert client.get("/api/openapi.json").status_code == 404


def test_openapi_docs_are_enabled_outside_production() -> None:
    with TestClient(create_app(Settings(app_env="local"))) as client:
        assert client.get("/api/docs").status_code == 200
        assert client.get("/api/openapi.json").status_code == 200

"""Shared pytest setup.

Tests always run against TEST_DATABASE_URL (a throwaway database), never the dev DB.
The environment is adjusted here, before any app module reads settings. The schema is
built once per run with Alembic (so migrations are tested too) and every table is
truncated after each test.
"""

import os
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path

_test_db_url = os.environ.get("TEST_DATABASE_URL")
if _test_db_url:
    os.environ["DATABASE_URL"] = _test_db_url
os.environ["APP_ENV"] = "test"
os.environ.setdefault("ARGON2_TIME_COST", "1")
os.environ.setdefault("ARGON2_MEMORY_KIB", "1024")
os.environ.setdefault("AUTH_RATE_LIMIT_PER_MINUTE", "100000")
# Tests talk to storage directly, so presigned URLs must use the reachable endpoint.
os.environ["S3_PUBLIC_ENDPOINT_URL"] = os.environ.get("S3_ENDPOINT_URL", "http://localhost:9000")
os.environ["S3_BUCKET_INVOICES"] = "test-invoices"
os.environ["S3_BUCKET_NOTICES"] = "test-notices"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import app.models_registry  # noqa: E402, F401
from app.core import clock  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.db import Base, get_engine, get_sessionmaker  # noqa: E402
from app.core.storage import get_storage  # noqa: E402
from app.core.tenancy import system_scope  # noqa: E402
from app.main import create_app  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def _migrated_database() -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    database = get_engine().url.database or ""
    if not database.endswith("_test"):
        pytest.exit(f"Refusing to wipe database '{database}': tests need a *_test database")
    with get_engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(config, "head")
    storage = get_storage()
    settings = get_settings()
    for bucket in (settings.s3_bucket_invoices, settings.s3_bucket_notices):
        storage.ensure_bucket(bucket)


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    yield
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db() -> Iterator[Session]:
    """A session for arranging test data. Unscoped (system) so it can see every school."""
    session = get_sessionmaker()()
    with system_scope(session):
        yield session
    session.close()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def freeze_time(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    """freeze_time(dt) makes clock.utcnow() return dt (timezone-aware)."""

    def _freeze(moment: datetime) -> None:
        monkeypatch.setattr(clock, "utcnow", lambda: moment)

    return _freeze

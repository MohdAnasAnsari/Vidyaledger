"""Shared pytest setup.

Tests always run against TEST_DATABASE_URL (a throwaway database), never the dev DB.
The environment is adjusted here, before any app module reads settings.
"""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

_test_db_url = os.environ.get("TEST_DATABASE_URL")
if _test_db_url:
    os.environ["DATABASE_URL"] = _test_db_url
os.environ["APP_ENV"] = "test"

from app.main import create_app  # noqa: E402  (must import after the env is set)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client

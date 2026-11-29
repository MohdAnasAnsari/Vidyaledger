from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import __version__
from app.core.db import get_session, make_engine
from app.main import create_app


def test_liveness_needs_no_database(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_readiness_reports_database_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__, "database": "ok"}


def test_readiness_returns_503_when_database_unreachable() -> None:
    # Port 1 on loopback refuses connections immediately.
    dead_engine = make_engine("postgresql+psycopg://nobody:nothing@127.0.0.1:1/none")

    def dead_session() -> Iterator[Session]:
        with Session(dead_engine) as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = dead_session
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "version": __version__,
        "database": "unreachable",
    }

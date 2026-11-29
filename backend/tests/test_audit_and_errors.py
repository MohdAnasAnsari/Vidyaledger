"""Audit log (SEC-03), error shape, request ids and PII masking (brief §9)."""

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.logging import _ContextFilter, mask_phone
from app.main import create_app
from app.modules.users.models import Role
from tests.factories import make_school_set


def test_audit_rows_record_actor_before_after_and_time(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    client.patch(
        f"/api/v1/teachers/{cast.teacher.id}",
        json={"full_name": "Renamed Teacher"},
        headers=cast.headers(Role.HEADMASTER),
    )

    logs = client.get(
        "/api/v1/audit-logs",
        params={"entity_id": str(cast.teacher.id)},
        headers=cast.headers(Role.HEADMASTER),
    ).json()

    assert logs["total"] == 1
    entry = logs["items"][0]
    assert entry["action"] == "UPDATE"
    assert entry["actor_user_id"] == str(cast.headmaster.id)
    assert entry["actor_role"] == "HEADMASTER"
    assert entry["before"] == {"full_name": "Teacher SVS"}
    assert entry["after"] == {"full_name": "Renamed Teacher"}
    assert entry["created_at"]


def test_audit_log_is_append_only_in_the_database(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    client.patch(
        f"/api/v1/teachers/{cast.teacher.id}",
        json={"full_name": "Someone Else"},
        headers=cast.headers(Role.HEADMASTER),
    )
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE audit_logs SET action = 'TAMPERED'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM audit_logs"))
    db.rollback()


def test_audit_viewer_is_scoped_to_the_school(client: TestClient, db: Session) -> None:
    a, b = make_school_set(db, "AAA"), make_school_set(db, "BBB")
    client.patch(
        f"/api/v1/teachers/{a.teacher.id}",
        json={"full_name": "Only In A"},
        headers=a.headers(Role.HEADMASTER),
    )
    seen_by_b = client.get("/api/v1/audit-logs", headers=b.headers(Role.HEADMASTER)).json()
    assert seen_by_b["total"] == 0


def test_errors_share_one_shape(client: TestClient) -> None:
    missing = client.get("/api/v1/does-not-exist")
    assert missing.status_code == 404
    assert missing.json() == {
        "error": {"code": "NOT_FOUND", "message": "Not found.", "details": {}}
    }


def test_unhandled_errors_hide_the_stack_trace() -> None:
    app = create_app()

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret internals")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom", headers={"X-Request-ID": "req-123"})

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert "secret internals" not in response.text
    assert body["error"]["details"]["request_id"] == "req-123"


def test_every_response_carries_a_request_id(client: TestClient) -> None:
    response = client.get("/health")
    assert len(response.headers["X-Request-ID"]) >= 16


def test_phone_numbers_are_masked_in_log_output() -> None:
    assert mask_phone("call 9876543210 now") == "call 98xxxxxx10 now"
    assert mask_phone("12345") == "12345"
    record = logging.LogRecord(
        "app.test", logging.INFO, __file__, 1, "user %s did it", ("9876543210",), None
    )
    assert _ContextFilter().filter(record)
    assert record.getMessage() == "user 98xxxxxx10 did it"

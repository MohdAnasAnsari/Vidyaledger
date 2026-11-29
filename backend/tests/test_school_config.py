"""Settings, feature flags and academic sessions (brief §4)."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.modules.schools.models import AcademicSession
from app.modules.users.models import Role
from tests.factories import make_school_set


def test_hm_reads_and_updates_settings_with_audit(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    hm = cast.headers(Role.HEADMASTER)

    current = client.get("/api/v1/settings", headers=hm)
    assert current.status_code == 200
    assert current.json()["weekly_off_days"] == ["SUN"]
    assert current.json()["session_start_month"] == 4

    updated = client.patch(
        "/api/v1/settings",
        json={"receipt_prefix": "SVS", "weekly_off_days": ["SAT", "SUN"], "upi_vpa": "school@upi"},
        headers=hm,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["weekly_off_days"] == ["SAT", "SUN"]

    entry = db.scalar(select(AuditLog).where(AuditLog.entity_type == "school_settings"))
    assert entry is not None
    assert entry.before == {"weekly_off_days": ["SUN"], "upi_vpa": None}
    assert entry.after == {"weekly_off_days": ["SAT", "SUN"], "upi_vpa": "school@upi"}


def test_settings_validation(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    hm = cast.headers(Role.HEADMASTER)
    for body in (
        {"receipt_prefix": "bad prefix"},
        {"weekly_off_days": ["FUNDAY"]},
        {"max_upload_mb": 50},
        {"unknown_field": 1},
    ):
        response = client.patch("/api/v1/settings", json=body, headers=hm)
        assert response.status_code == 422, body


def test_feature_flags_toggle_and_everyone_can_read(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    flags = client.get("/api/v1/feature-flags", headers=cast.headers(Role.STUDENT)).json()
    assert flags["upi_pay_link"] is False
    assert flags["notices"] is True

    changed = client.patch(
        "/api/v1/feature-flags",
        json={"flags": {"upi_pay_link": True}},
        headers=cast.headers(Role.HEADMASTER),
    )
    assert changed.status_code == 200
    assert changed.json()["upi_pay_link"] is True
    me = client.get("/api/v1/me", headers=cast.headers(Role.TEACHER)).json()
    assert me["feature_flags"]["upi_pay_link"] is True

    unknown = client.patch(
        "/api/v1/feature-flags",
        json={"flags": {"rocket_launch": True}},
        headers=cast.headers(Role.HEADMASTER),
    )
    assert unknown.status_code == 422


def test_school_starts_with_one_current_session(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    sessions = client.get("/api/v1/sessions", headers=cast.headers(Role.TEACHER)).json()
    assert len(sessions) == 1
    assert sessions[0]["is_current"] is True


def test_new_session_can_become_current_and_only_one_is_current(
    client: TestClient, db: Session
) -> None:
    cast = make_school_set(db)
    hm = cast.headers(Role.HEADMASTER)

    created = client.post(
        "/api/v1/sessions",
        json={"name": "2030-31", "start_date": "2030-04-01", "end_date": "2031-03-31"},
        headers=hm,
    )
    assert created.status_code == 201, created.text
    assert created.json()["is_current"] is False

    made = client.post(f"/api/v1/sessions/{created.json()['id']}/make-current", headers=hm)
    assert made.status_code == 200
    current = db.scalars(
        select(AcademicSession).where(
            AcademicSession.school_id == cast.school.id, AcademicSession.is_current.is_(True)
        )
    ).all()
    assert [s.name for s in current] == ["2030-31"]

    duplicate = client.post(
        "/api/v1/sessions",
        json={"name": "2030-31", "start_date": "2030-04-01", "end_date": "2031-03-31"},
        headers=hm,
    )
    assert duplicate.status_code == 409

    backwards = client.post(
        "/api/v1/sessions",
        json={"name": "2031-32", "start_date": "2032-04-01", "end_date": "2031-03-31"},
        headers=hm,
    )
    assert backwards.status_code == 422


def test_sessions_are_per_school(client: TestClient, db: Session) -> None:
    a, b = make_school_set(db, "AAA"), make_school_set(db, "BBB")
    a_session = client.get("/api/v1/sessions", headers=a.headers(Role.HEADMASTER)).json()[0]
    response = client.post(
        f"/api/v1/sessions/{a_session['id']}/make-current", headers=b.headers(Role.HEADMASTER)
    )
    assert response.status_code == 404

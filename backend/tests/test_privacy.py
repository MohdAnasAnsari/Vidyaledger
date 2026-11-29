"""DPDP (brief §9): HM exports a student's data; anonymizes a student who has left."""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.modules.students.models import Student, StudentUserLink
from app.modules.users.models import Role, User
from tests.factories import make_school_set, make_student, parent_headers
from tests.money_helpers import JULY_15, by_month, fee_world, ledger, pay


def test_hm_exports_everything_about_a_student(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    w = fee_world(db)
    kid = make_student(
        db,
        w.cast.school,
        w.cls,
        full_name="आरव शर्मा",
        subjects=[w.math],
        join_date=date(2026, 7, 1),
    )
    assert pay(client, w, kid.student.id, 300).status_code == 201
    url = f"/api/v1/students/{kid.student.id}/export"

    response = client.get(url, headers=w.hm)
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    data = response.json()
    assert data["student"]["full_name"] == "आरव शर्मा"
    assert data["student"]["consent_given_at"] is not None
    assert data["logins"][0]["phone"] == kid.login_phone
    assert [s["subject"] for s in data["subjects"]] == ["Mathematics"]
    assert data["dues"][0]["month"] == "2026-07-01"
    assert data["payments"][0]["invoice_no"].startswith("SVS/")
    assert data["payments"][0]["allocations"] == [{"month": "2026-07-01", "amount_paise": 30_000}]

    assert client.get(url, headers=w.cast.headers(Role.TEACHER)).status_code == 403
    assert client.get(url, headers=parent_headers(db, kid)).status_code == 403
    other = make_school_set(db, "BBB")
    assert client.get(url, headers=other.headers(Role.HEADMASTER)).status_code == 404


def test_anonymize_keeps_money_records_and_scrubs_the_family(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    w = fee_world(db)
    leaver = make_student(
        db,
        w.cast.school,
        w.cls,
        full_name="Rohan Verma",
        subjects=[w.math],
        join_date=date(2026, 7, 1),
    )
    sibling_a = make_student(
        db, w.cast.school, w.cls, full_name="Kavya Gupta", join_date=date(2026, 7, 1)
    )
    sibling_b = make_student(
        db,
        w.cast.school,
        w.cls,
        full_name="Ishaan Gupta",
        father_phone=sibling_a.login_phone,
        join_date=date(2026, 7, 1),
    )
    assert pay(client, w, leaver.student.id, 300).status_code == 201
    url = f"/api/v1/students/{leaver.student.id}/anonymize"

    still_active = client.post(url, json={"confirm": True}, headers=w.hm)
    assert still_active.status_code == 409
    assert still_active.json()["error"]["code"] == "STUDENT_NOT_LEFT"
    for kid in (leaver, sibling_b):
        left = client.post(
            f"/api/v1/students/{kid.student.id}/leave",
            json={"leave_date": "2026-07-15"},
            headers=w.hm,
        )
        assert left.status_code == 200, left.text
    assert client.post(url, json={}, headers=w.hm).status_code == 422  # must confirm
    assert (
        client.post(url, json={"confirm": True}, headers=w.cast.headers(Role.TEACHER)).status_code
        == 403
    )

    done = client.post(url, json={"confirm": True}, headers=w.hm)
    assert done.status_code == 200, done.text
    assert done.json()["full_name"] == f"Former student #{str(leaver.student.id)[:8]}"
    db.expire_all()
    student = db.get(Student, leaver.student.id)
    assert student is not None
    assert student.father_name == "Former parent"
    assert student.father_phone.startswith("0")
    assert student.address is None
    assert student.student_phone is None
    family = db.scalar(select(User).where(User.phone == leaver.login_phone))
    assert family is None  # login scrubbed: the phone is gone
    # Money history is intact.
    assert by_month(ledger(client, w, leaver.student.id))["2026-07"]["status"] == "PAID"
    assert client.post(url, json={"confirm": True}, headers=w.hm).status_code == 409

    # A login shared with a sibling who still studies here keeps working, minus the link.
    sibling_url = f"/api/v1/students/{sibling_b.student.id}/anonymize"
    assert client.post(sibling_url, json={"confirm": True}, headers=w.hm).status_code == 200
    shared = db.scalar(select(User).where(User.phone == sibling_a.login_phone))
    assert shared is not None
    assert shared.is_active
    linked = set(
        db.scalars(select(StudentUserLink.student_id).where(StudentUserLink.user_id == shared.id))
    )
    assert linked == {sibling_a.student.id}
    assert db.scalar(
        select(AuditLog).where(
            AuditLog.action == "ANONYMIZE", AuditLog.entity_id == str(leaver.student.id)
        )
    )

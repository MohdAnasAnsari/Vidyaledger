"""Teacher management by the Headmaster (brief §6)."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.modules.users.models import Role
from tests.factories import DEFAULT_PASSWORD, make_school_set, make_user

BASE = "/api/v1/teachers"


def test_hm_creates_teacher_who_must_change_password(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    hm = cast.headers(Role.HEADMASTER)

    created = client.post(
        BASE, json={"full_name": "  Ravi   Kumar ", "phone": "98765 43210"}, headers=hm
    )

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["full_name"] == "Ravi Kumar"
    assert body["phone"] == "9876543210"
    assert body["must_change_secret"] is True
    temporary = body["temporary_password"]
    assert len(temporary) >= 8
    login = client.post(
        "/api/v1/auth/login",
        json={"kind": "staff", "phone": "9876543210", "secret": temporary},
    )
    assert login.status_code == 200
    assert login.json()["user"]["must_change_secret"] is True
    entry = db.scalar(select(AuditLog).where(AuditLog.entity_id == body["id"]))
    assert entry is not None
    assert entry.action == "CREATE"
    assert entry.actor_user_id == cast.headmaster.id
    assert "password" not in str(entry.after)


def test_create_teacher_validation_and_duplicates(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    hm = cast.headers(Role.HEADMASTER)

    bad = client.post(BASE, json={"full_name": "R", "phone": "12345"}, headers=hm)
    assert bad.status_code == 422
    fields = {tuple(f["loc"]) for f in bad.json()["error"]["details"]["fields"]}
    assert ("body", "phone") in fields
    assert ("body", "full_name") in fields

    duplicate = client.post(
        BASE, json={"full_name": "Dup Licate", "phone": cast.teacher.phone}, headers=hm
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "PHONE_TAKEN"


def test_list_search_and_paginate(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    for i in range(3):
        make_user(db, cast.school, Role.TEACHER, full_name=f"Zed Teacher {i}")
    hm = cast.headers(Role.HEADMASTER)

    page = client.get(BASE, params={"limit": 2, "page": 1}, headers=hm).json()
    assert page["total"] == 4
    assert len(page["items"]) == 2

    found = client.get(BASE, params={"search": "zed"}, headers=hm).json()
    assert found["total"] == 3

    too_big = client.get(BASE, params={"limit": 101}, headers=hm)
    assert too_big.status_code == 422


def test_reset_password_invalidates_the_old_one(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    reset = client.post(
        f"{BASE}/{cast.teacher.id}/reset-password", headers=cast.headers(Role.HEADMASTER)
    )
    assert reset.status_code == 200
    new_password = reset.json()["temporary_password"]

    def login(secret: str) -> int:
        return client.post(
            "/api/v1/auth/login",
            json={"kind": "staff", "phone": cast.teacher.phone, "secret": secret},
        ).status_code

    assert login(DEFAULT_PASSWORD) == 401
    assert login(new_password) == 200
    actions = set(
        db.scalars(select(AuditLog.action).where(AuditLog.entity_id == str(cast.teacher.id)))
    )
    assert "RESET_PASSWORD" in actions


def test_other_school_teacher_is_invisible(client: TestClient, db: Session) -> None:
    """IDOR: school B's headmaster cannot read or change school A's teacher (404)."""
    a, b = make_school_set(db, "AAA"), make_school_set(db, "BBB")
    hm_b = b.headers(Role.HEADMASTER)

    assert client.get(f"{BASE}/{a.teacher.id}", headers=hm_b).status_code == 404
    patch = client.patch(f"{BASE}/{a.teacher.id}", json={"is_active": False}, headers=hm_b)
    assert patch.status_code == 404
    reset = client.post(f"{BASE}/{a.teacher.id}/reset-password", headers=hm_b)
    assert reset.status_code == 404
    listed = client.get(BASE, headers=hm_b).json()
    assert str(a.teacher.id) not in {t["id"] for t in listed["items"]}


def test_teacher_and_student_cannot_manage_teachers(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    for role in (Role.TEACHER, Role.STUDENT):
        response = client.post(
            BASE,
            json={"full_name": "New Person", "phone": "9123456789"},
            headers=cast.headers(role),
        )
        assert response.status_code == 403

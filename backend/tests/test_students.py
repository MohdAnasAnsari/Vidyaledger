"""Students: in-app add, siblings, permissions, lifecycle, PIN reset (brief §6-§8, AUTH-04/11,
INT-08)."""

from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.modules.students.models import StudentSubject
from app.modules.users.models import Role
from tests.factories import (
    make_class,
    make_school_set,
    make_student,
    make_subject,
    make_user,
)

LOGIN = "/api/v1/auth/login"


def _student_body(cls_id: str, subject_ids: list[str], **extra: object) -> dict[str, object]:
    body: dict[str, object] = {
        "full_name": "Aarav Sharma",
        "father_name": "Rakesh Sharma",
        "father_phone": "9811122233",
        "class_id": cls_id,
        "subject_ids": subject_ids,
        "join_date": date.today().replace(day=1).isoformat(),
        "consent_confirmed": True,
    }
    body.update(extra)
    return body


def _login_student(
    client: TestClient, phone: str, pin: str, *, set_pin: str | None = None
) -> dict[str, str]:
    """Log in; with set_pin, also complete the forced first-login PIN change."""
    response = client.post(LOGIN, json={"kind": "student", "phone": phone, "secret": pin})
    assert response.status_code == 200, response.text
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    if set_pin:
        changed = client.post(
            "/api/v1/auth/change-secret",
            json={"current_secret": pin, "new_secret": set_pin},
            headers=headers,
        )
        assert changed.status_code == 200, changed.text
        headers = {"Authorization": f"Bearer {changed.json()['access_token']}"}
    return headers


def test_teacher_adds_student_in_app_and_parent_logs_in(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    math = make_subject(db, cast.school, "MATH")
    six = make_class(db, cast.school, subjects=[math])

    created = client.post(
        "/api/v1/students",
        json=_student_body(str(six.id), [str(math.id)]),
        headers=cast.headers(Role.TEACHER),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    student = body["student"]
    assert student["status"] == "ACTIVE"
    assert student["source"] == "APP"
    assert student["roll_no"] == 1
    assert student["created_by_name"] == cast.teacher.full_name
    assert [s["code"] for s in student["subjects"]] == ["MATH"]
    assert body["login_phone"] == "9811122233"
    assert len(body["one_time_pin"]) == 6

    # 'Added by' filter (INT-08)
    listed = client.get(
        "/api/v1/students",
        params={"added_by": str(cast.teacher.id)},
        headers=cast.headers(Role.HEADMASTER),
    ).json()
    assert listed["total"] == 1
    assert listed["items"][0]["created_by_name"] == cast.teacher.full_name

    headers = _login_student(client, "9811122233", body["one_time_pin"])
    me = client.get("/api/v1/me", headers=headers).json()
    assert me["must_change_secret"] is True
    assert [s["full_name"] for s in me["students"]] == ["Aarav Sharma"]


def test_add_student_validation(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    math, sci = make_subject(db, cast.school, "MATH"), make_subject(db, cast.school, "SCI")
    six = make_class(db, cast.school, subjects=[math])
    hm = cast.headers(Role.HEADMASTER)

    no_consent = client.post(
        "/api/v1/students", json=_student_body(str(six.id), [], consent_confirmed=False), headers=hm
    )
    assert no_consent.status_code == 422
    assert no_consent.json()["error"]["code"] == "CONSENT_REQUIRED"

    not_offered = client.post(
        "/api/v1/students", json=_student_body(str(six.id), [str(sci.id)]), headers=hm
    )
    assert not_offered.status_code == 422
    assert not_offered.json()["error"]["code"] == "SUBJECT_NOT_IN_CLASS"

    bad_phone = client.post(
        "/api/v1/students", json=_student_body(str(six.id), [], father_phone="12345"), headers=hm
    )
    assert bad_phone.status_code == 422

    first = client.post(
        "/api/v1/students", json=_student_body(str(six.id), [], roll_no=7), headers=hm
    )
    assert first.status_code == 201
    taken = client.post(
        "/api/v1/students",
        json=_student_body(
            str(six.id), [], roll_no=7, father_phone="9811122299", full_name="Other Kid"
        ),
        headers=hm,
    )
    assert taken.status_code == 409
    assert taken.json()["error"]["code"] == "ROLL_NO_TAKEN"
    auto = client.post(
        "/api/v1/students",
        json=_student_body(str(six.id), [], father_phone="9811122299", full_name="Next Kid"),
        headers=hm,
    )
    assert auto.json()["student"]["roll_no"] == 8


def test_siblings_share_one_login_and_switch(client: TestClient, db: Session) -> None:
    """AUTH-04: two children, one father mobile -> one login sees both."""
    cast = make_school_set(db)
    six, seven = make_class(db, cast.school), make_class(db, cast.school, name="7")
    first = make_student(db, cast.school, six, full_name="Aarav Sharma", father_phone="9822233344")
    second = make_student(
        db, cast.school, seven, full_name="Diya Sharma", father_phone="9822233344"
    )
    assert first.one_time_pin is not None
    assert second.one_time_pin is None
    assert second.login_existing is True

    headers = _login_student(client, "9822233344", first.one_time_pin, set_pin="750284")
    me = client.get("/api/v1/me", headers=headers).json()
    assert {s["full_name"] for s in me["students"]} == {"Aarav Sharma", "Diya Sharma"}

    for created in (first, second):
        picked = client.post(
            "/api/v1/auth/select-student",
            json={"student_id": str(created.student.id)},
            headers=headers,
        )
        assert picked.status_code == 200
        detail = client.get(f"/api/v1/students/{created.student.id}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["full_name"] == created.student.full_name

    stranger = make_student(db, cast.school, six, full_name="Someone Else")
    assert client.get(f"/api/v1/students/{stranger.student.id}", headers=headers).status_code == 404
    refused = client.post(
        "/api/v1/auth/select-student",
        json={"student_id": str(stranger.student.id)},
        headers=headers,
    )
    assert refused.status_code == 404


def test_teacher_edit_rules(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    six, seven = make_class(db, cast.school), make_class(db, cast.school, name="7")
    created = make_student(db, cast.school, six)
    sid = created.student.id
    teacher = cast.headers(Role.TEACHER)

    spelling = client.patch(
        f"/api/v1/students/{sid}", json={"full_name": "Aarav  Sharmaa"}, headers=teacher
    )
    assert spelling.status_code == 200, spelling.text
    assert spelling.json()["student"]["full_name"] == "Aarav Sharmaa"
    entry = db.scalar(
        select(AuditLog).where(AuditLog.entity_id == str(sid), AuditLog.action == "UPDATE")
    )
    assert entry is not None
    assert entry.before == {"full_name": "Aarav Sharma"}

    move = client.patch(
        f"/api/v1/students/{sid}", json={"class_id": str(seven.id)}, headers=teacher
    )
    assert move.status_code == 403
    assert move.json()["error"]["code"] == "FIELD_NOT_EDITABLE"

    by_hm = client.patch(
        f"/api/v1/students/{sid}",
        json={"class_id": str(seven.id)},
        headers=cast.headers(Role.HEADMASTER),
    )
    assert by_hm.status_code == 200
    assert by_hm.json()["student"]["class_label"] == "7-A"


def test_draft_students_and_activation(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    six, seven = make_class(db, cast.school), make_class(db, cast.school, name="7")
    other_teacher = make_user(db, cast.school, Role.TEACHER)
    from tests.factories import auth_headers

    draft = client.post(
        "/api/v1/students",
        json=_student_body(str(six.id), [], activate=False),
        headers=cast.headers(Role.TEACHER),
    )
    assert draft.status_code == 201
    assert draft.json()["student"]["status"] == "PENDING"
    assert draft.json()["one_time_pin"] is None
    sid = draft.json()["student"]["id"]

    # Creator may change anything while PENDING (even class); another teacher may not.
    own = client.patch(
        f"/api/v1/students/{sid}",
        json={"class_id": str(seven.id)},
        headers=cast.headers(Role.TEACHER),
    )
    assert own.status_code == 200
    other = client.patch(
        f"/api/v1/students/{sid}",
        json={"full_name": "Nope Nope"},
        headers=auth_headers(other_teacher),
    )
    assert other.status_code == 403

    activated = client.post(f"/api/v1/students/{sid}/activate", headers=cast.headers(Role.TEACHER))
    assert activated.status_code == 200, activated.text
    assert activated.json()["student"]["status"] == "ACTIVE"
    assert activated.json()["student"]["roll_no"] == 1
    assert len(activated.json()["one_time_pin"]) == 6


def test_subject_change_applies_from_next_month(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    cast = make_school_set(db)
    math, eng = make_subject(db, cast.school, "MATH"), make_subject(db, cast.school, "ENG")
    six = make_class(db, cast.school, subjects=[math, eng])
    freeze_time(datetime(2026, 7, 15, 6, 0, tzinfo=UTC))
    created = make_student(db, cast.school, six, subjects=[math], join_date=date(2026, 4, 1))

    changed = client.post(
        f"/api/v1/students/{created.student.id}/subjects",
        json={"subject_ids": [str(eng.id)]},
        headers=cast.headers(Role.HEADMASTER),
    )
    assert changed.status_code == 200, changed.text
    rows = {
        (r.subject_id, r.from_month, r.to_month)
        for r in db.scalars(
            select(StudentSubject).where(StudentSubject.student_id == created.student.id)
        )
    }
    assert rows == {
        (math.id, date(2026, 4, 1), date(2026, 7, 1)),  # still charged in July
        (eng.id, date(2026, 8, 1), None),  # from August
    }
    teacher_try = client.post(
        f"/api/v1/students/{created.student.id}/subjects",
        json={"subject_ids": []},
        headers=cast.headers(Role.TEACHER),
    )
    assert teacher_try.status_code == 403


def test_student_leaves(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    cast = make_school_set(db)
    math = make_subject(db, cast.school, "MATH")
    six = make_class(db, cast.school, subjects=[math])
    freeze_time(datetime(2026, 9, 10, 6, 0, tzinfo=UTC))
    created = make_student(db, cast.school, six, subjects=[math], join_date=date(2026, 4, 1))
    hm = cast.headers(Role.HEADMASTER)

    before_join = client.post(
        f"/api/v1/students/{created.student.id}/leave",
        json={"leave_date": "2026-03-01"},
        headers=hm,
    )
    assert before_join.status_code == 422
    left = client.post(
        f"/api/v1/students/{created.student.id}/leave",
        json={"leave_date": "2026-09-20"},
        headers=hm,
    )
    assert left.status_code == 200
    assert left.json()["status"] == "LEFT"
    row = db.scalar(select(StudentSubject).where(StudentSubject.student_id == created.student.id))
    assert row is not None
    assert row.to_month == date(2026, 9, 1)
    again = client.post(
        f"/api/v1/students/{created.student.id}/leave",
        json={"leave_date": "2026-09-21"},
        headers=hm,
    )
    assert again.status_code == 409


def test_reset_pin(client: TestClient, db: Session) -> None:
    """AUTH-11: new one-time PIN works, old PIN fails, audit row created."""
    cast = make_school_set(db)
    six = make_class(db, cast.school)
    created = make_student(db, cast.school, six, father_phone="9833344455")
    assert created.one_time_pin is not None

    reset = client.post(
        f"/api/v1/students/{created.student.id}/reset-pin", headers=cast.headers(Role.TEACHER)
    )
    assert reset.status_code == 200
    new_pin = reset.json()["one_time_pin"]
    assert reset.json()["login_phone"] == "9833344455"

    old = client.post(
        LOGIN, json={"kind": "student", "phone": "9833344455", "secret": created.one_time_pin}
    )
    assert old.status_code == 401
    _login_student(client, "9833344455", new_pin)
    assert db.scalar(select(AuditLog).where(AuditLog.action == "RESET_PIN")) is not None


def test_father_phone_change_moves_the_login(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    six = make_class(db, cast.school)
    created = make_student(db, cast.school, six, father_phone="9844455566")
    changed = client.patch(
        f"/api/v1/students/{created.student.id}",
        json={"father_phone": "9844455577"},
        headers=cast.headers(Role.TEACHER),
    )
    assert changed.status_code == 200
    new_pin = changed.json()["one_time_pin"]
    assert new_pin

    old_login = _login_student(client, "9844455566", created.one_time_pin or "")
    assert client.get("/api/v1/me", headers=old_login).json()["students"] == []
    new_login = _login_student(client, "9844455577", new_pin)
    assert len(client.get("/api/v1/me", headers=new_login).json()["students"]) == 1


def test_students_of_other_schools_are_invisible(client: TestClient, db: Session) -> None:
    a, b = make_school_set(db, "AAA"), make_school_set(db, "BBB")
    created = make_student(db, a.school, make_class(db, a.school))
    for role in (Role.HEADMASTER, Role.TEACHER):
        assert (
            client.get(
                f"/api/v1/students/{created.student.id}", headers=b.headers(role)
            ).status_code
            == 404
        )
    assert client.get("/api/v1/students", headers=b.headers(Role.HEADMASTER)).json()["total"] == 0
    patch = client.patch(
        f"/api/v1/students/{created.student.id}",
        json={"full_name": "Hijack Ed"},
        headers=b.headers(Role.HEADMASTER),
    )
    assert patch.status_code == 404

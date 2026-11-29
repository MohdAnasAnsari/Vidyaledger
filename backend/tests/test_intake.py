"""Google Form intake webhook + review (brief §8.1, tracker INT-01..INT-09)."""

import json
import time
from datetime import date
from typing import Any

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.schools.models import School
from app.modules.students.intake import signature_for
from app.modules.students.models import IntakeSubmission, Student
from app.modules.users.models import Role
from tests.factories import SchoolSet, make_class, make_school_set, make_student, make_subject


def _fields(**overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "student_name": "  aarav   sharma ",
        "father_name": "RAKESH SHARMA",
        "student_phone": "",
        "father_phone": "+91 98111 22233",
        "class": "Class VI-A",
        "subjects": ["Mathematics", "english"],
        "join_date": date.today().replace(day=1).isoformat(),
        "address": "12 MG Road",
        "dob": "15/08/2014",
        "consent": "I agree",
    }
    fields.update(overrides)
    return fields


def _post(
    client: TestClient,
    school: School,
    payload: dict[str, Any],
    *,
    secret: str | None = None,
    timestamp: int | None = None,
) -> Response:
    body = json.dumps(payload).encode()
    ts = str(timestamp if timestamp is not None else int(time.time()))
    return client.post(
        f"/api/v1/intake/google-form/{school.code}",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Timestamp": ts,
            "X-Signature": signature_for(secret or school.intake_secret, ts, body),
        },
    )


def _setup(db: Session) -> tuple[SchoolSet, Any, Any, Any]:
    cast = make_school_set(db)
    math = make_subject(db, cast.school, "MATH", "Mathematics")
    eng = make_subject(db, cast.school, "ENG", "English")
    six = make_class(db, cast.school, name="6", section="A", subjects=[math, eng])
    return cast, six, math, eng


def _count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(IntakeSubmission)) or 0


def test_valid_submission_lands_in_the_pending_queue(client: TestClient, db: Session) -> None:
    """INT-01 (API side): all fields normalised and visible to reviewers."""
    cast, six, math, eng = _setup(db)

    response = _post(client, cast.school, {"external_id": "resp-1", "fields": _fields()})

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "PENDING"
    queue = client.get(
        "/api/v1/intake", params={"status": "PENDING"}, headers=cast.headers(Role.TEACHER)
    )
    item = queue.json()["items"][0]
    n = item["normalized"]
    assert n["full_name"] == "Aarav Sharma"
    assert n["father_name"] == "Rakesh Sharma"
    assert n["father_phone"] == "9811122233"
    assert n["class_label"] == "6-A"
    assert set(item["suggested_subject_ids"]) == {str(math.id), str(eng.id)}
    assert n["dob"] == "2014-08-15"
    assert item["validation_errors"] == []
    assert item["suggested_class_id"] == str(six.id)
    assert item["consent_given_at"] is not None


def test_wrong_signature_is_rejected_and_nothing_stored(client: TestClient, db: Session) -> None:
    """INT-02"""
    cast, *_ = _setup(db)
    response = _post(
        client, cast.school, {"external_id": "x", "fields": _fields()}, secret="not-the-secret"
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "SIGNATURE_INVALID"
    unsigned = client.post(
        f"/api/v1/intake/google-form/{cast.school.code}", json={"external_id": "y"}
    )
    assert unsigned.status_code == 401
    assert _count(db) == 0


def test_stale_timestamp_is_rejected(client: TestClient, db: Session) -> None:
    """INT-03: replay older than 5 minutes is blocked even with a valid signature."""
    cast, *_ = _setup(db)
    old = int(time.time()) - 301
    response = _post(client, cast.school, {"external_id": "x", "fields": _fields()}, timestamp=old)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TIMESTAMP_STALE"
    assert _count(db) == 0


def test_same_response_twice_creates_one_row(client: TestClient, db: Session) -> None:
    """INT-04"""
    cast, *_ = _setup(db)
    first = _post(client, cast.school, {"external_id": "resp-9", "fields": _fields()})
    second = _post(client, cast.school, {"external_id": "resp-9", "fields": _fields()})
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["id"] == first.json()["id"]
    assert _count(db) == 1


def test_existing_child_is_flagged_as_possible_duplicate(client: TestClient, db: Session) -> None:
    """INT-05: still reviewable (and approvable)."""
    cast, six, *_ = _setup(db)
    make_student(db, cast.school, six, full_name="Aarav Sharma", father_name="Rakesh Sharma")
    response = _post(
        client, cast.school, {"external_id": "dup-1", "fields": _fields(father_phone="9811100000")}
    )
    assert response.json()["status"] == "DUPLICATE"
    item = client.get(
        f"/api/v1/intake/{response.json()['id']}", headers=cast.headers(Role.TEACHER)
    ).json()
    assert item["duplicate_student_ids"][0].startswith("student:")


def test_invalid_mobile_and_unknown_class_are_kept_with_errors(
    client: TestClient, db: Session
) -> None:
    """INT-06"""
    cast, *_ = _setup(db)
    response = _post(
        client,
        cast.school,
        {
            "external_id": "bad-1",
            "fields": _fields(father_phone="12345", **{"class": "Class 11"}, subjects=["Dance"]),
        },
    )
    assert response.status_code == 201
    item = client.get(
        f"/api/v1/intake/{response.json()['id']}", headers=cast.headers(Role.TEACHER)
    ).json()
    assert item["status"] == "PENDING"
    fields = {e["field"] for e in item["validation_errors"]}
    assert {"father_phone", "class_id", "subject_ids"} <= fields
    assert item["normalized"]["father_phone"] == "12345"


def test_teacher_approves_a_submission(client: TestClient, db: Session) -> None:
    """INT-07: student ACTIVE, subjects saved, roll set, one-time PIN, added by the teacher."""
    cast, *_ = _setup(db)
    sub_id = _post(client, cast.school, {"external_id": "ok-1", "fields": _fields()}).json()["id"]
    item = client.get(f"/api/v1/intake/{sub_id}", headers=cast.headers(Role.TEACHER)).json()
    n = item["normalized"]

    approved = client.post(
        f"/api/v1/intake/{sub_id}/approve",
        json={
            "full_name": n["full_name"],
            "father_name": n["father_name"],
            "father_phone": n["father_phone"],
            "class_id": item["suggested_class_id"],
            "subject_ids": item["suggested_subject_ids"],
            "join_date": n["join_date"],
            "dob": n["dob"],
            "address": n["address"],
        },
        headers=cast.headers(Role.TEACHER),
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["student"]["status"] == "ACTIVE"
    assert body["student"]["source"] == "GOOGLE_FORM"
    assert body["student"]["roll_no"] == 1
    assert body["student"]["created_by_name"] == cast.teacher.full_name
    assert {s["code"] for s in body["student"]["subjects"]} == {"MATH", "ENG"}
    assert len(body["one_time_pin"]) == 6

    login = client.post(
        "/api/v1/auth/login",
        json={"kind": "student", "phone": "9811122233", "secret": body["one_time_pin"]},
    )
    assert login.status_code == 200

    again = client.post(
        f"/api/v1/intake/{sub_id}/approve", json={}, headers=cast.headers(Role.TEACHER)
    )
    assert again.status_code in (409, 422)
    student = db.scalar(select(Student).where(Student.id == body["student"]["id"]))
    assert student is not None
    assert student.created_by == cast.teacher.id
    assert student.consent_given_at is not None


def test_unticked_consent_is_flagged_and_blocks_approval_until_confirmed(
    client: TestClient, db: Session
) -> None:
    """INT-09"""
    cast, six, *_ = _setup(db)
    sub_id = _post(
        client, cast.school, {"external_id": "nc-1", "fields": _fields(consent="")}
    ).json()["id"]
    item = client.get(f"/api/v1/intake/{sub_id}", headers=cast.headers(Role.TEACHER)).json()
    assert "consent" in {e["field"] for e in item["validation_errors"]}
    assert item["consent_given_at"] is None

    body = {
        "full_name": "Aarav Sharma",
        "father_name": "Rakesh Sharma",
        "father_phone": "9811122233",
        "class_id": str(six.id),
        "subject_ids": [],
        "join_date": date.today().replace(day=1).isoformat(),
    }
    blocked = client.post(
        f"/api/v1/intake/{sub_id}/approve", json=body, headers=cast.headers(Role.TEACHER)
    )
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "CONSENT_REQUIRED"

    ok = client.post(
        f"/api/v1/intake/{sub_id}/approve",
        json={**body, "consent_confirmed": True},
        headers=cast.headers(Role.TEACHER),
    )
    assert ok.status_code == 200
    assert ok.json()["student"]["consent_given_at"] is not None


def test_reject_needs_a_reason(client: TestClient, db: Session) -> None:
    cast, *_ = _setup(db)
    sub_id = _post(client, cast.school, {"external_id": "rj-1", "fields": _fields()}).json()["id"]
    hm = cast.headers(Role.HEADMASTER)
    assert (
        client.post(f"/api/v1/intake/{sub_id}/reject", json={"reason": ""}, headers=hm).status_code
        == 422
    )
    rejected = client.post(
        f"/api/v1/intake/{sub_id}/reject", json={"reason": "Wrong school"}, headers=hm
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert (
        client.post(
            f"/api/v1/intake/{sub_id}/reject", json={"reason": "again"}, headers=hm
        ).status_code
        == 409
    )


def test_disabled_feature_and_unknown_school(client: TestClient, db: Session) -> None:
    cast, *_ = _setup(db)
    client.patch(
        "/api/v1/feature-flags",
        json={"flags": {"google_form_intake": False}},
        headers=cast.headers(Role.HEADMASTER),
    )
    off = _post(client, cast.school, {"external_id": "f-1", "fields": _fields()})
    assert off.status_code == 403
    assert off.json()["error"]["code"] == "FEATURE_DISABLED"
    queue = client.get("/api/v1/intake", headers=cast.headers(Role.TEACHER))
    assert queue.status_code == 403

    ghost = School(name="Ghost", code="NOPE", intake_secret="x")
    unknown = _post(client, ghost, {"external_id": "g-1", "fields": _fields()})
    assert unknown.status_code == 404


def test_intake_config_and_rotation(client: TestClient, db: Session) -> None:
    cast, *_ = _setup(db)
    hm = cast.headers(Role.HEADMASTER)
    config = client.get("/api/v1/settings/intake", headers=hm).json()
    assert config["webhook_path"] == f"/api/v1/intake/google-form/{cast.school.code}"
    rotated = client.post("/api/v1/settings/intake/rotate", headers=hm).json()
    assert rotated["secret"] != config["secret"]
    stale_secret = _post(
        client, cast.school, {"external_id": "r-1", "fields": _fields()}, secret=config["secret"]
    )
    assert stale_secret.status_code == 401


def test_other_school_submissions_are_invisible(client: TestClient, db: Session) -> None:
    cast, *_ = _setup(db)
    other = make_school_set(db, "BBB")
    sub_id = _post(client, cast.school, {"external_id": "iso-1", "fields": _fields()}).json()["id"]
    assert (
        client.get(f"/api/v1/intake/{sub_id}", headers=other.headers(Role.TEACHER)).status_code
        == 404
    )
    assert client.get("/api/v1/intake", headers=other.headers(Role.TEACHER)).json()["total"] == 0

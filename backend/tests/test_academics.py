"""Classes, subjects, class subjects and teacher assignments (brief §5, §6)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.users.models import Role
from tests.factories import assign_teacher, make_class, make_school_set, make_subject


def test_hm_sets_up_classes_and_subjects(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    hm = cast.headers(Role.HEADMASTER)

    math = client.post("/api/v1/subjects", json={"name": "Mathematics", "code": "math"}, headers=hm)
    assert math.status_code == 201, math.text
    assert math.json()["code"] == "MATH"
    english = client.post("/api/v1/subjects", json={"name": "English", "code": "ENG"}, headers=hm)
    dup = client.post("/api/v1/subjects", json={"name": "Maths", "code": "MATH"}, headers=hm)
    assert dup.status_code == 409

    six_a = client.post("/api/v1/classes", json={"name": "6", "section": "a"}, headers=hm)
    assert six_a.status_code == 201, six_a.text
    assert six_a.json()["label"] == "6-A"
    again = client.post("/api/v1/classes", json={"name": "6", "section": "A"}, headers=hm)
    assert again.status_code == 409
    seven = client.post("/api/v1/classes", json={"name": "7"}, headers=hm)
    assert seven.status_code == 201
    no_section_again = client.post("/api/v1/classes", json={"name": "7"}, headers=hm)
    assert no_section_again.status_code == 409  # NULLS NOT DISTINCT

    class_id = six_a.json()["id"]
    subjects = client.put(
        f"/api/v1/classes/{class_id}/subjects",
        json={"subject_ids": [math.json()["id"], english.json()["id"]]},
        headers=hm,
    )
    assert subjects.status_code == 200
    assert {s["code"] for s in subjects.json()} == {"MATH", "ENG"}

    listed = client.get("/api/v1/classes", headers=cast.headers(Role.TEACHER)).json()
    assert [c["label"] for c in listed] == ["6-A", "7"]
    assert {s["code"] for s in listed[0]["subjects"]} == {"MATH", "ENG"}

    unknown = client.put(
        f"/api/v1/classes/{class_id}/subjects",
        json={"subject_ids": ["00000000-0000-4000-8000-000000000000"]},
        headers=hm,
    )
    assert unknown.status_code == 422


def test_teacher_assignments(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    math, sci = make_subject(db, cast.school, "MATH"), make_subject(db, cast.school, "SCI")
    six = make_class(db, cast.school, subjects=[math])
    seven = make_class(db, cast.school, name="7", section=None)
    hm = cast.headers(Role.HEADMASTER)

    created = client.post(
        "/api/v1/teacher-assignments",
        json={
            "teacher_user_id": str(cast.teacher.id),
            "class_id": str(six.id),
            "subject_id": str(math.id),
            "is_class_teacher": True,
        },
        headers=hm,
    )
    assert created.status_code == 201, created.text
    assert created.json()["class_label"] == "6-A"
    assert created.json()["subject_name"] == "Math"

    not_offered = client.post(
        "/api/v1/teacher-assignments",
        json={
            "teacher_user_id": str(cast.teacher.id),
            "class_id": str(six.id),
            "subject_id": str(sci.id),
        },
        headers=hm,
    )
    assert not_offered.status_code == 422
    dup = client.post(
        "/api/v1/teacher-assignments",
        json={
            "teacher_user_id": str(cast.teacher.id),
            "class_id": str(six.id),
            "subject_id": str(math.id),
        },
        headers=hm,
    )
    assert dup.status_code == 409

    mine = client.get("/api/v1/classes", params={"mine": True}, headers=cast.headers(Role.TEACHER))
    assert [c["id"] for c in mine.json()] == [str(six.id)]
    assert str(seven.id) not in {c["id"] for c in mine.json()}

    toggled = client.patch(
        f"/api/v1/teacher-assignments/{created.json()['id']}",
        json={"is_class_teacher": False},
        headers=hm,
    )
    assert toggled.json()["is_class_teacher"] is False
    removed = client.delete(f"/api/v1/teacher-assignments/{created.json()['id']}", headers=hm)
    assert removed.status_code == 204
    assert (
        client.get(
            "/api/v1/classes", params={"mine": True}, headers=cast.headers(Role.TEACHER)
        ).json()
        == []
    )


def test_teacher_only_sees_own_assignments(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    from tests.factories import make_user

    other = make_user(db, cast.school, Role.TEACHER)
    six = make_class(db, cast.school)
    assign_teacher(db, cast.teacher, six)
    assign_teacher(db, other, six)

    seen = client.get(
        "/api/v1/teacher-assignments",
        params={"teacher_id": str(other.id)},
        headers=cast.headers(Role.TEACHER),
    ).json()
    assert {a["teacher_user_id"] for a in seen} == {str(cast.teacher.id)}
    assert (
        len(client.get("/api/v1/teacher-assignments", headers=cast.headers(Role.HEADMASTER)).json())
        == 2
    )


def test_other_school_classes_are_invisible(client: TestClient, db: Session) -> None:
    a, b = make_school_set(db, "AAA"), make_school_set(db, "BBB")
    six_a = make_class(db, a.school)
    hm_b = b.headers(Role.HEADMASTER)

    assert (
        client.patch(f"/api/v1/classes/{six_a.id}", json={"name": "9"}, headers=hm_b).status_code
        == 404
    )
    assert client.get("/api/v1/classes", headers=hm_b).json() == []
    cross = client.post(
        "/api/v1/teacher-assignments",
        json={"teacher_user_id": str(a.teacher.id), "class_id": str(six_a.id)},
        headers=hm_b,
    )
    assert cross.status_code == 404

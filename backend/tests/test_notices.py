"""Notices / assignments / files (brief §8.9; tracker NOT-01..NOT-04)."""

import io
import zipfile
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.academics.models import SchoolClass
from app.modules.notifications.models import Notification
from app.modules.students.service import CreatedStudent
from app.modules.users.models import Role
from tests.factories import (
    SchoolSet,
    assign_teacher,
    make_class,
    make_school_set,
    make_student,
    parent_headers,
)

PDF = b"%PDF-1.4\n" + b"0" * 200


@dataclass
class World:
    cast: SchoolSet
    six: SchoolClass
    seven: SchoolClass
    a1: CreatedStudent
    a2: CreatedStudent
    b1: CreatedStudent


def _world(db: Session) -> World:
    cast = make_school_set(db)
    six, seven = make_class(db, cast.school), make_class(db, cast.school, name="7")
    assign_teacher(db, cast.teacher, six)
    return World(
        cast,
        six,
        seven,
        make_student(db, cast.school, six, full_name="Six One"),
        make_student(db, cast.school, six, full_name="Six Two"),
        make_student(db, cast.school, seven, full_name="Seven One"),
    )


def _post(
    client: TestClient,
    headers: dict[str, str],
    *,
    audience: str = "CLASS",
    class_ids: list[Any] | None = None,
    student_ids: list[Any] | None = None,
    file: tuple[str, bytes, str] | None = None,
    **fields: str,
) -> httpx.Response:
    data: dict[str, Any] = {
        "type": "ASSIGNMENT",
        "title": "Chapter 3 worksheet",
        "audience": audience,
    }
    data.update(fields)
    if class_ids:
        data["class_ids"] = [str(c) for c in class_ids]
    if student_ids:
        data["student_ids"] = [str(s) for s in student_ids]
    return client.post(
        "/api/v1/notices", data=data, files={"file": file} if file else None, headers=headers
    )


def test_teacher_posts_pdf_to_own_class_only_that_class_hears(
    client: TestClient, db: Session
) -> None:
    """NOT-01"""
    w = _world(db)
    response = _post(
        client,
        w.cast.headers(Role.TEACHER),
        class_ids=[w.six.id],
        file=("ws.pdf", PDF, "application/pdf"),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["has_file"] is True
    assert body["recipient_count"] == 2
    assert body["targets"] == ["6-A"]

    for created, expected in ((w.a1, 1), (w.a2, 1), (w.b1, 0)):
        feed = client.get("/api/v1/notices", headers=parent_headers(db, created)).json()
        assert feed["total"] == expected
    notified = {n.title for n in db.scalars(select(Notification))}
    assert notified == {"Assignment: Chapter 3 worksheet"}
    assert len(db.scalars(select(Notification)).all()) == 2

    link = client.get(f"/api/v1/notices/{body['id']}/file-link", headers=parent_headers(db, w.a1))
    assert link.status_code == 200
    assert httpx.get(link.json()["url"], timeout=10).content == PDF


def test_teacher_posts_to_one_student(client: TestClient, db: Session) -> None:
    """NOT-02"""
    w = _world(db)
    response = _post(
        client, w.cast.headers(Role.TEACHER), audience="STUDENTS", student_ids=[w.a2.student.id]
    )
    assert response.status_code == 201, response.text
    assert client.get("/api/v1/notices", headers=parent_headers(db, w.a2)).json()["total"] == 1
    assert client.get("/api/v1/notices", headers=parent_headers(db, w.a1)).json()["total"] == 0
    detail = client.get(
        f"/api/v1/notices/{response.json()['id']}", headers=parent_headers(db, w.a1)
    )
    assert detail.status_code == 404


def test_bad_files_are_rejected(client: TestClient, db: Session) -> None:
    """NOT-03: > 10 MB, or an .exe renamed to .pdf (checked by content)."""
    w = _world(db)
    teacher = w.cast.headers(Role.TEACHER)
    big = _post(
        client,
        teacher,
        class_ids=[w.six.id],
        file=("big.pdf", b"%PDF-" + b"0" * (10 * 1024 * 1024), "application/pdf"),
    )
    assert big.status_code == 422
    assert big.json()["error"]["code"] == "FILE_TOO_LARGE"
    exe = _post(
        client,
        teacher,
        class_ids=[w.six.id],
        file=("virus.pdf", b"MZ\x90\x00" + b"0" * 100, "application/pdf"),
    )
    assert exe.status_code == 422
    assert exe.json()["error"]["code"] == "FILE_TYPE_NOT_ALLOWED"
    zip_bytes = io.BytesIO()
    with zipfile.ZipFile(zip_bytes, "w") as archive:
        archive.writestr("payload.txt", "not a docx")
    fake_docx = _post(
        client,
        teacher,
        class_ids=[w.six.id],
        file=("a.docx", zip_bytes.getvalue(), "application/zip"),
    )
    assert fake_docx.status_code == 422
    docx = io.BytesIO()
    with zipfile.ZipFile(docx, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
    ok = _post(
        client,
        teacher,
        class_ids=[w.six.id],
        file=("ok.docx", docx.getvalue(), "application/octet-stream"),
    )
    assert ok.status_code == 201
    assert (
        _post(client, teacher, class_ids=[w.six.id], link_url="http://insecure.example").status_code
        == 422
    )


def test_opening_marks_read_and_teacher_sees_the_count(client: TestClient, db: Session) -> None:
    """NOT-04"""
    w = _world(db)
    notice_id = _post(client, w.cast.headers(Role.TEACHER), class_ids=[w.six.id]).json()["id"]
    parent = parent_headers(db, w.a1)
    assert client.get("/api/v1/notices", headers=parent).json()["unread"] == 1
    read = client.post(f"/api/v1/notices/{notice_id}/read", json={}, headers=parent)
    assert read.status_code == 200
    feed = client.get("/api/v1/notices", headers=parent).json()
    assert feed["unread"] == 0
    assert feed["items"][0]["read_at"] is not None
    staff = client.get(f"/api/v1/notices/{notice_id}", headers=w.cast.headers(Role.TEACHER)).json()
    assert (staff["read_count"], staff["recipient_count"]) == (1, 2)


def test_audience_rules(client: TestClient, db: Session) -> None:
    w = _world(db)
    teacher, hm = w.cast.headers(Role.TEACHER), w.cast.headers(Role.HEADMASTER)
    not_mine = _post(client, teacher, class_ids=[w.seven.id])
    assert not_mine.status_code == 403
    assert not_mine.json()["error"]["code"] == "NOT_YOUR_CLASS"
    assert (
        _post(client, teacher, audience="STUDENTS", student_ids=[w.b1.student.id]).status_code
        == 403
    )
    assert _post(client, teacher, audience="ALL_SCHOOL").status_code == 403
    assert _post(client, teacher, class_ids=[]).status_code == 422
    whole = _post(client, hm, audience="ALL_SCHOOL", type="NOTICE", title="Holiday on Friday")
    assert whole.status_code == 201
    assert whole.json()["recipient_count"] == 3


def test_late_joiners_do_not_see_older_posts(client: TestClient, db: Session) -> None:
    """D-029"""
    w = _world(db)
    _post(client, w.cast.headers(Role.TEACHER), class_ids=[w.six.id])
    late = make_student(db, w.cast.school, w.six, full_name="Late Comer")
    assert client.get("/api/v1/notices", headers=parent_headers(db, late)).json()["total"] == 0


def test_only_author_or_hm_can_see_edit_delete(client: TestClient, db: Session) -> None:
    w = _world(db)
    from tests.factories import auth_headers, make_user

    other_teacher = auth_headers(make_user(db, w.cast.school, Role.TEACHER))
    notice_id = _post(client, w.cast.headers(Role.TEACHER), class_ids=[w.six.id]).json()["id"]
    assert client.get(f"/api/v1/notices/{notice_id}", headers=other_teacher).status_code == 404
    assert (
        client.patch(
            f"/api/v1/notices/{notice_id}", json={"title": "X"}, headers=other_teacher
        ).status_code
        == 404
    )

    edited = client.patch(
        f"/api/v1/notices/{notice_id}",
        json={"title": "Chapter 3 worksheet (corrected)", "notify_again": True},
        headers=w.cast.headers(Role.TEACHER),
    )
    assert edited.status_code == 200
    titles = sorted(n.title for n in db.scalars(select(Notification)))
    assert "Updated: Assignment: Chapter 3 worksheet (corrected)" in titles

    assert (
        client.delete(
            f"/api/v1/notices/{notice_id}", headers=w.cast.headers(Role.HEADMASTER)
        ).status_code
        == 204
    )
    assert client.get("/api/v1/notices", headers=parent_headers(db, w.a1)).json()["total"] == 0


def test_feature_flag_off_blocks_notices(client: TestClient, db: Session) -> None:
    w = _world(db)
    client.patch(
        "/api/v1/feature-flags",
        json={"flags": {"notices": False}},
        headers=w.cast.headers(Role.HEADMASTER),
    )
    response = client.get("/api/v1/notices", headers=w.cast.headers(Role.TEACHER))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FEATURE_DISABLED"


def test_other_school_cannot_see_notices(client: TestClient, db: Session) -> None:
    w = _world(db)
    other = make_school_set(db, "BBB")
    notice_id = _post(client, w.cast.headers(Role.TEACHER), class_ids=[w.six.id]).json()["id"]
    for role in (Role.HEADMASTER, Role.TEACHER):
        assert (
            client.get(f"/api/v1/notices/{notice_id}", headers=other.headers(role)).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/notices/{notice_id}/file-link", headers=other.headers(role)
            ).status_code
            == 404
        )

"""Student and teacher attendance (brief §8.7, §8.8; tracker ATT-01..07, TAT-01..04)."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.modules.academics.models import SchoolClass
from app.modules.attendance.models import StudentAttendance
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

JULY_10 = datetime(2026, 7, 10, 5, 0, tzinfo=UTC)  # Friday, 10:30 IST
JOB = {"X-Job-Token": "dev-only-job-token"}


@dataclass
class World:
    cast: SchoolSet
    six: SchoolClass
    seven: SchoolClass
    kids: list[CreatedStudent]


def _world(db: Session) -> World:
    cast = make_school_set(db)
    six, seven = make_class(db, cast.school), make_class(db, cast.school, name="7")
    assign_teacher(db, cast.teacher, six)
    kids = [
        make_student(db, cast.school, six, full_name=f"Kid {i}", join_date=date(2026, 4, 1))
        for i in range(3)
    ]
    return World(cast, six, seven, kids)


def _mark(
    client: TestClient,
    w: World,
    day: str,
    statuses: list[str],
    *,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> Any:
    entries = [
        {"student_id": str(k.student.id), "status": s}
        for k, s in zip(w.kids, statuses, strict=False)
    ]
    return client.post(
        "/api/v1/attendance/students/bulk",
        json={"class_id": str(w.six.id), "date": day, "entries": entries, **extra},
        headers=headers or w.cast.headers(Role.TEACHER),
    )


def test_bulk_mark_and_resave_updates_without_duplicates(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """ATT-01"""
    freeze_time(JULY_10)
    w = _world(db)
    first = _mark(client, w, "2026-07-10", ["PRESENT", "ABSENT", "PRESENT"])
    assert first.status_code == 200, first.text
    assert first.json() == {"created": 3, "changed": 0, "unchanged": 0}
    again = _mark(client, w, "2026-07-10", ["PRESENT", "PRESENT", "LEAVE"])
    assert again.json() == {"created": 0, "changed": 2, "unchanged": 1}
    assert db.scalar(select(func.count()).select_from(StudentAttendance)) == 3

    roster = client.get(
        "/api/v1/attendance/students",
        params={"class_id": str(w.six.id), "date": "2026-07-10"},
        headers=w.cast.headers(Role.TEACHER),
    ).json()
    assert [r["status"] for r in roster["rows"]] == ["PRESENT", "PRESENT", "LEAVE"]
    assert roster["editable"] is True


def test_teacher_cannot_mark_a_class_they_do_not_teach(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """ATT-02"""
    freeze_time(JULY_10)
    w = _world(db)
    other = make_student(db, w.cast.school, w.seven, full_name="Seven Kid")
    response = client.post(
        "/api/v1/attendance/students/bulk",
        json={
            "class_id": str(w.seven.id),
            "date": "2026-07-10",
            "entries": [{"student_id": str(other.student.id), "status": "PRESENT"}],
        },
        headers=w.cast.headers(Role.TEACHER),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "NOT_YOUR_CLASS"
    roster = client.get(
        "/api/v1/attendance/students",
        params={"class_id": str(w.seven.id)},
        headers=w.cast.headers(Role.TEACHER),
    )
    assert roster.status_code == 403


def test_holidays_and_weekly_offs_are_refused_unless_hm_overrides(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """ATT-03"""
    freeze_time(JULY_10)
    w = _world(db)
    hm = w.cast.headers(Role.HEADMASTER)
    assert (
        client.post(
            "/api/v1/holidays", json={"date": "2026-07-09", "name": "Local festival"}, headers=hm
        ).status_code
        == 201
    )
    client.patch("/api/v1/settings", json={"student_attendance_edit_days": 7}, headers=hm)

    holiday = _mark(client, w, "2026-07-09", ["PRESENT"] * 3)
    assert holiday.status_code == 422
    assert holiday.json()["error"]["code"] == "HOLIDAY"
    assert "Local festival" in holiday.json()["error"]["message"]
    sunday = _mark(client, w, "2026-07-05", ["PRESENT"] * 3)
    assert sunday.status_code == 422
    assert sunday.json()["error"]["details"]["reason"] == "Weekly off"
    teacher_override = _mark(client, w, "2026-07-09", ["PRESENT"] * 3, override_holiday=True)
    assert teacher_override.status_code == 422
    hm_override = _mark(client, w, "2026-07-09", ["PRESENT"] * 3, headers=hm, override_holiday=True)
    assert hm_override.status_code == 200


def test_edit_window_for_teachers_and_hm_any_date_with_audit(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """ATT-04"""
    freeze_time(datetime(2026, 7, 8, 5, 0, tzinfo=UTC))
    w = _world(db)
    assert _mark(client, w, "2026-07-08", ["PRESENT"] * 3).status_code == 200
    freeze_time(JULY_10)
    late = _mark(client, w, "2026-07-08", ["ABSENT"] * 3)
    assert late.status_code == 403
    assert late.json()["error"]["code"] == "EDIT_WINDOW_CLOSED"
    future = _mark(
        client, w, "2026-07-11", ["PRESENT"] * 3, headers=w.cast.headers(Role.HEADMASTER)
    )
    assert future.status_code == 422

    by_hm = _mark(
        client,
        w,
        "2026-07-08",
        ["ABSENT", "PRESENT", "PRESENT"],
        headers=w.cast.headers(Role.HEADMASTER),
    )
    assert by_hm.json()["changed"] == 1
    entry = db.scalar(
        select(AuditLog).where(
            AuditLog.entity_type == "student_attendance", AuditLog.action == "UPDATE"
        )
    )
    assert entry is not None
    assert entry.before == {"status": "PRESENT", "date": "2026-07-08"}
    assert entry.actor_role == "HEADMASTER"

    client.patch(
        "/api/v1/settings",
        json={"student_attendance_edit_days": 2},
        headers=w.cast.headers(Role.HEADMASTER),
    )
    assert _mark(client, w, "2026-07-08", ["LEAVE"] * 3).status_code == 200


def test_monthly_report_numbers(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """ATT-05: working days, present, absent, leave, half-day = 0.5, percentage."""
    freeze_time(JULY_10)
    w = _world(db)
    hm = w.cast.headers(Role.HEADMASTER)
    client.post("/api/v1/holidays", json={"date": "2026-07-03", "name": "Holiday"}, headers=hm)
    kid = w.kids[0]
    plan = {
        "2026-07-01": "PRESENT",
        "2026-07-02": "PRESENT",
        "2026-07-06": "ABSENT",
        "2026-07-07": "LEAVE",
        "2026-07-08": "HALF_DAY",
        "2026-07-09": "PRESENT",
        "2026-07-10": "PRESENT",
    }
    for day, status in plan.items():
        response = client.post(
            "/api/v1/attendance/students/bulk",
            json={
                "class_id": str(w.six.id),
                "date": day,
                "entries": [{"student_id": str(kid.student.id), "status": status}],
            },
            headers=hm,
        )
        assert response.status_code == 200, (day, response.text)

    report = client.get(
        f"/api/v1/attendance/students/{kid.student.id}/report",
        params={"month": "2026-07"},
        headers=hm,
    ).json()
    # Jul 1-10 = 10 days, minus Sunday 5th and the holiday on the 3rd = 8 working days.
    assert report["summary"] == {
        "working_days": 8,
        "present": 4,
        "absent": 1,
        "leave": 1,
        "half_day": 1,
        "not_marked": 1,  # Saturday the 4th
        "percentage": 56.2,  # (4 + 0.5) / 8
    }
    days = {d["date"]: d for d in report["days"]}
    assert days["2026-07-05"]["off"] == "Weekly off"
    assert days["2026-07-11"]["in_range"] is False  # future


def test_mid_month_joiner_is_not_listed_or_counted_before_joining(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """ATT-07"""
    freeze_time(JULY_10)
    w = _world(db)
    late = make_student(db, w.cast.school, w.six, full_name="Late Kid", join_date=date(2026, 7, 8))
    hm = w.cast.headers(Role.HEADMASTER)
    roster = client.get(
        "/api/v1/attendance/students",
        params={"class_id": str(w.six.id), "date": "2026-07-07"},
        headers=hm,
    ).json()
    assert "Late Kid" not in {r["full_name"] for r in roster["rows"]}
    marked = client.post(
        "/api/v1/attendance/students/bulk",
        json={
            "class_id": str(w.six.id),
            "date": "2026-07-07",
            "entries": [{"student_id": str(late.student.id), "status": "PRESENT"}],
        },
        headers=hm,
    )
    assert marked.status_code == 422
    report = client.get(
        f"/api/v1/attendance/students/{late.student.id}/report",
        params={"month": "2026-07"},
        headers=hm,
    ).json()
    assert report["summary"]["working_days"] == 3  # 8th, 9th, 10th


def test_monthly_notify_job_and_pdf_report(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """ATT-06: every family gets 'report ready' once; the PDF downloads."""
    freeze_time(JULY_10)
    w = _world(db)
    first = client.post("/api/v1/internal/jobs/monthly-attendance-notify", headers=JOB)
    assert first.status_code == 200
    assert first.json()["detail"] == "2026-06"
    assert first.json()["schools"] == [{"school_code": "SVS", "count": 3}]
    again = client.post("/api/v1/internal/jobs/monthly-attendance-notify", headers=JOB)
    assert again.json()["schools"] == [{"school_code": "SVS", "count": 0}]
    titles = {n.title for n in db.scalars(select(Notification))}
    assert titles == {"Attendance report for June 2026 is ready"}

    parent = parent_headers(db, w.kids[0])
    pdf = client.get(
        f"/api/v1/attendance/students/{w.kids[0].student.id}/report",
        params={"month": "2026-06", "format": "pdf"},
        headers=parent,
    )
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    other = client.get(f"/api/v1/attendance/students/{w.kids[1].student.id}/report", headers=parent)
    assert other.status_code == 404


def test_teacher_checks_in_once_with_server_time(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """TAT-01 + TAT-02: today's date and time from the server; a client date is ignored."""
    freeze_time(JULY_10)
    w = _world(db)
    teacher = w.cast.headers(Role.TEACHER)
    first = client.post(
        "/api/v1/attendance/teachers/check-in", json={"date": "2026-01-01"}, headers=teacher
    )
    assert first.status_code == 201, first.text
    assert first.json()["date"] == "2026-07-10"
    assert first.json()["check_in_at"].startswith("2026-07-10T05:00:00")
    assert first.json()["source"] == "SELF"
    second = client.post("/api/v1/attendance/teachers/check-in", headers=teacher)
    assert second.status_code == 200
    assert second.json()["already_marked"] is True
    assert second.json()["id"] == first.json()["id"]

    past = client.put(
        f"/api/v1/attendance/teachers/{w.cast.teacher.id}/2026-07-01",
        json={"status": "PRESENT"},
        headers=teacher,
    )
    assert past.status_code == 403
    assert (
        client.post(
            "/api/v1/attendance/teachers/check-in", headers=w.cast.headers(Role.HEADMASTER)
        ).status_code
        == 403
    )

    note = client.patch(
        "/api/v1/attendance/teachers/me/note", json={"note": "Leaving at 1 pm"}, headers=teacher
    )
    assert note.json()["note"] == "Leaving at 1 pm"
    old = client.patch(
        "/api/v1/attendance/teachers/me/note",
        json={"note": "x", "date": "2026-07-01"},
        headers=teacher,
    )
    assert old.status_code == 403


def test_hm_edits_a_teacher_day_and_unmarked_days_stay_not_marked(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """TAT-03 + TAT-04"""
    freeze_time(JULY_10)
    w = _world(db)
    hm = w.cast.headers(Role.HEADMASTER)
    edited = client.put(
        f"/api/v1/attendance/teachers/{w.cast.teacher.id}/2026-07-08",
        json={"status": "LEAVE", "note": "Approved leave"},
        headers=hm,
    )
    assert edited.status_code == 200
    assert edited.json()["source"] == "HEADMASTER"
    assert (
        db.scalar(select(AuditLog).where(AuditLog.entity_type == "teacher_attendance")) is not None
    )

    month = client.get(
        "/api/v1/attendance/teachers", params={"month": "2026-07"}, headers=hm
    ).json()
    assert len(month) == 1
    summary = month[0]["summary"]
    assert summary["leave"] == 1
    assert summary["working_days"] == 9  # Jul 1-10 minus Sunday the 5th
    assert summary["not_marked"] == 8  # never auto-ABSENT (D-030)
    assert summary["absent"] == 0
    own = client.get("/api/v1/attendance/teachers", headers=w.cast.headers(Role.TEACHER)).json()
    assert [m["teacher_id"] for m in own] == [str(w.cast.teacher.id)]


def test_feature_flags_and_other_schools(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_10)
    w = _world(db)
    other = make_school_set(db, "BBB")
    roster = client.get(
        "/api/v1/attendance/students",
        params={"class_id": str(w.six.id)},
        headers=other.headers(Role.HEADMASTER),
    )
    assert roster.status_code == 404
    hm = w.cast.headers(Role.HEADMASTER)
    client.patch(
        "/api/v1/feature-flags", json={"flags": {"attendance_teachers": False}}, headers=hm
    )
    off = client.post("/api/v1/attendance/teachers/check-in", headers=w.cast.headers(Role.TEACHER))
    assert off.status_code == 403
    assert off.json()["error"]["code"] == "FEATURE_DISABLED"
    dup = client.post(
        "/api/v1/holidays", json={"date": "2026-08-15", "name": "Independence Day"}, headers=hm
    )
    assert dup.status_code == 201
    assert (
        client.post(
            "/api/v1/holidays", json={"date": "2026-08-15", "name": "Again"}, headers=hm
        ).status_code
        == 409
    )
    listed = client.get(
        "/api/v1/holidays", params={"year": 2026}, headers=parent_headers(db, w.kids[0])
    ).json()
    assert [h["name"] for h in listed] == ["Independence Day"]
    assert client.delete(f"/api/v1/holidays/{dup.json()['id']}", headers=hm).status_code == 204

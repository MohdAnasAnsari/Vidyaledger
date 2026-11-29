"""HM dashboard, class fee view, defaulters and CSV exports (brief §8.12)."""

import csv
import io
from dataclasses import dataclass
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.reports.export import cell, rupees
from app.modules.students.service import CreatedStudent
from app.modules.users.models import Role
from tests.factories import assign_teacher, make_school_set, make_student, parent_headers
from tests.money_helpers import JULY_15, FeeWorld, fee_world, pay

JOB = {"X-Job-Token": "dev-only-job-token"}
APRIL = date(2026, 4, 1)


@dataclass
class Class6:
    world: FeeWorld
    paid: CreatedStudent  # pays July in full
    partial: CreatedStudent  # pays part of July
    unpaid: CreatedStudent  # pays nothing, June and July open
    by_teacher: CreatedStudent  # added in the app by the teacher, July open


def _class6(client: TestClient, db: Session) -> Class6:
    w = fee_world(db)
    every = [w.math, w.eng, w.sci]  # ₹900 a month
    paid = make_student(
        db, w.cast.school, w.cls, full_name="Aarav Paid", subjects=every, join_date=APRIL
    )
    partial = make_student(
        db, w.cast.school, w.cls, full_name="Bhavna Partial", subjects=every, join_date=APRIL
    )
    unpaid = make_student(
        db,
        w.cast.school,
        w.cls,
        full_name="Chetan Unpaid",
        subjects=every,
        join_date=date(2026, 6, 1),
    )
    by_teacher = make_student(
        db,
        w.cast.school,
        w.cls,
        full_name="Divya Teacher",
        subjects=[w.math],
        join_date=date(2026, 7, 1),
        actor=w.cast.teacher,
    )
    for month in ("2026-06", "2026-07"):
        response = client.post(
            "/api/v1/internal/jobs/generate-dues", params={"month": month}, headers=JOB
        )
        assert response.status_code == 200, response.text
    # Paid and Partial settle June first (FIFO), then July.
    assert pay(client, w, paid.student.id, 1800).status_code == 201
    assert pay(client, w, partial.student.id, 1300, note="=1+2").status_code == 201
    return Class6(w, paid, partial, unpaid, by_teacher)


def test_class_fee_view_statuses_filters_and_summary(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    c = _class6(client, db)
    url = "/api/v1/reports/class-fees"
    params = {"class_id": str(c.world.cls.id), "month": "2026-07"}

    view = client.get(url, params=params, headers=c.world.hm)
    assert view.status_code == 200, view.text
    data = view.json()
    assert data["class_label"] == "6-A"
    rows = {r["full_name"]: r for r in data["items"]}
    assert rows["Aarav Paid"]["status"] == "PAID"
    assert rows["Bhavna Partial"]["status"] == "PARTIAL"
    assert rows["Bhavna Partial"]["paid_paise"] == 40_000
    assert rows["Bhavna Partial"]["balance_paise"] == 50_000
    assert rows["Chetan Unpaid"]["status"] == "DUE"
    assert rows["Chetan Unpaid"]["total_pending_paise"] == 180_000
    assert rows["Divya Teacher"]["added_by_name"] == "Teacher SVS"
    assert rows["Divya Teacher"]["amount_paise"] == 30_000
    assert data["summary"]["students"] == 4
    assert data["summary"]["counts"] == {"PAID": 1, "PARTIAL": 1, "DUE": 2, "NONE": 0}
    assert data["summary"]["billed_paise"] == 300_000
    assert data["summary"]["paid_paise"] == 130_000
    assert data["added_by_options"] == [{"id": str(c.world.cast.teacher.id), "name": "Teacher SVS"}]

    partial_only = client.get(url, params={**params, "status": "PARTIAL"}, headers=c.world.hm)
    assert [r["full_name"] for r in partial_only.json()["items"]] == ["Bhavna Partial"]
    mine = client.get(
        url, params={**params, "added_by": str(c.world.cast.teacher.id)}, headers=c.world.hm
    )
    assert [r["full_name"] for r in mine.json()["items"]] == ["Divya Teacher"]
    paged = client.get(url, params={**params, "limit": 2, "page": 2}, headers=c.world.hm).json()
    assert paged["total"] == 4
    assert len(paged["items"]) == 2

    # May: before anyone had dues generated -> NONE; Divya hadn't joined yet.
    may = client.get(url, params={**params, "month": "2026-05"}, headers=c.world.hm).json()
    assert may["summary"]["students"] == 2
    assert {r["status"] for r in may["items"]} == {"NONE"}

    # Teachers read; families and other schools don't.
    assert (
        client.get(url, params=params, headers=c.world.cast.headers(Role.TEACHER)).status_code
        == 200
    )
    assert client.get(url, params=params, headers=parent_headers(db, c.paid)).status_code == 403
    other = make_school_set(db, "BBB")
    assert client.get(url, params=params, headers=other.headers(Role.HEADMASTER)).status_code == 404


def test_dashboard_numbers(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    c = _class6(client, db)
    assign_teacher(db, c.world.cast.teacher, c.world.cls)
    teacher = c.world.cast.headers(Role.TEACHER)
    entries = [
        {"student_id": str(c.paid.student.id), "status": "PRESENT"},
        {"student_id": str(c.partial.student.id), "status": "ABSENT"},
        {"student_id": str(c.unpaid.student.id), "status": "HALF_DAY"},
    ]
    marked = client.post(
        "/api/v1/attendance/students/bulk",
        json={"class_id": str(c.world.cls.id), "date": "2026-07-15", "entries": entries},
        headers=teacher,
    )
    assert marked.status_code == 200, marked.text
    assert client.post("/api/v1/attendance/teachers/check-in", headers=teacher).status_code == 201

    response = client.get("/api/v1/reports/dashboard", headers=c.world.hm)
    assert response.status_code == 200, response.text
    d = response.json()
    assert d["month"] == "2026-07-01"
    assert d["fees"] == {
        "billed_paise": 300_000,
        "collected_paise": 130_000,
        "pending_paise": 170_000,
        "received_paise": 310_000,
        "outstanding_paise": 260_000,
    }
    assert d["defaulters"] == 1  # Chetan: June still open
    assert d["attendance_today"]["marked"] == 3
    assert d["attendance_today"]["percentage"] == 50.0
    assert d["attendance_today"]["classes_marked"] == 1
    assert d["attendance_today"]["active_students"] == 4
    assert d["teachers_today"] == {"marked": 1, "total": 1}
    assert d["pending_claims"] is None  # UPI flag off
    assert client.get("/api/v1/reports/dashboard", headers=teacher).status_code == 403

    today = client.get("/api/v1/attendance/students/today", headers=teacher).json()
    assert today["classes"] == [
        {"class_id": str(c.world.cls.id), "label": "6-A", "students": 4, "marked": 3}
    ]


def _read_csv(body: bytes) -> list[list[str]]:
    assert body.startswith(b"\xef\xbb\xbf")  # BOM so Excel reads UTF-8
    return list(csv.reader(io.StringIO(body.decode("utf-8-sig"))))


def test_defaulters_list_and_csv(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    c = _class6(client, db)
    url = "/api/v1/reports/defaulters"
    listed = client.get(url, headers=c.world.cast.headers(Role.TEACHER))
    assert listed.status_code == 200
    data = listed.json()
    assert [r["full_name"] for r in data["items"]] == ["Chetan Unpaid"]
    assert data["items"][0]["oldest_month"] == "2026-06-01"
    assert data["items"][0]["open_months"] == 2
    assert data["total_pending_paise"] == 180_000
    assert client.get(url, params={"older_than_months": 2}, headers=c.world.hm).json()["total"] == 0

    exported = client.get("/api/v1/exports/defaulters.csv", headers=c.world.hm)
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")
    assert "attachment" in exported.headers["content-disposition"]
    rows = _read_csv(exported.content)
    assert rows[0][:3] == ["Class", "Roll", "Student"]
    assert rows[1][2] == "Chetan Unpaid"
    assert rows[1][-1] == "1800.00"
    teacher_csv = client.get(
        "/api/v1/exports/defaulters.csv", headers=c.world.cast.headers(Role.TEACHER)
    )
    assert teacher_csv.status_code == 403


def test_exports(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    c = _class6(client, db)
    hindi = make_student(
        db, c.world.cast.school, c.world.cls, full_name="आरव शर्मा", join_date=APRIL
    )
    hm = c.world.hm

    students = _read_csv(client.get("/api/v1/exports/students.csv", headers=hm).content)
    names = [r[2] for r in students[1:]]
    assert "आरव शर्मा" in names
    assert len(names) == 5
    assert students[1][0] == "6-A"

    payments = client.get("/api/v1/exports/payments.csv", headers=hm)
    rows = _read_csv(payments.content)
    assert rows[0][5] == "Amount (Rs)"
    assert sorted(r[5] for r in rows[1:]) == ["1300.00", "1800.00"]
    noted = next(r for r in rows[1:] if r[4] == "Bhavna Partial")
    assert noted[-1] == "'=1+2"  # formula neutralised (CSV injection)
    assert noted[1].startswith("SVS/")  # invoice number
    empty = client.get(
        "/api/v1/exports/payments.csv",
        params={"from": "2026-06-01", "to": "2026-06-30"},
        headers=hm,
    )
    assert len(_read_csv(empty.content)) == 1
    bad = client.get(
        "/api/v1/exports/payments.csv",
        params={"from": "2026-07-10", "to": "2026-07-01"},
        headers=hm,
    )
    assert bad.status_code == 422

    assign_teacher(db, c.world.cast.teacher, c.world.cls)
    client.post(
        "/api/v1/attendance/students/bulk",
        json={
            "class_id": str(c.world.cls.id),
            "date": "2026-07-01",
            "entries": [{"student_id": str(hindi.student.id), "status": "ABSENT"}],
        },
        headers=hm,
    )
    register = _read_csv(
        client.get(
            "/api/v1/exports/attendance.csv", params={"month": "2026-07"}, headers=hm
        ).content
    )
    header = register[0]
    assert header[3:5] == ["1", "2"]
    assert header[33] == "31"
    assert header[-1] == "%"
    row = next(r for r in register[1:] if r[2] == "आरव शर्मा")
    assert row[3] == "A"
    assert row[header.index("Absent")] == "1"

    teacher = c.world.cast.headers(Role.TEACHER)
    for path in ("students.csv", "payments.csv", "attendance.csv"):
        assert client.get(f"/api/v1/exports/{path}", headers=teacher).status_code == 403


def test_csv_cells_neutralise_formulas() -> None:
    assert cell("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert cell("@SUM(A1)") == "'@SUM(A1)"
    assert cell("+91 98765") == "'+91 98765"
    assert cell("-12.50") == "-12.50"  # plain numbers stay numbers
    assert cell("Ravi") == "Ravi"
    assert cell(None) == ""
    assert cell(date(2026, 7, 1)) == "2026-07-01"
    assert rupees(123456) == "1234.56"
    assert rupees(-5) == "-0.05"

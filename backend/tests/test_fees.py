"""Fee setup and monthly dues (brief §8.2, §8.3; tracker FEE-01..FEE-10, AUTH-08)."""

from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.modules.fees.models import FeeDue
from app.modules.users.models import Role
from tests.factories import auth_headers, make_student
from tests.money_helpers import APRIL, JULY_15, by_month, fee_world, ledger

JOB = {"X-Job-Token": "dev-only-job-token"}


def test_hm_sets_up_subject_fees(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """FEE-01: Math 300, Eng 200, Sci 400 for class 6, visible on the setup page."""
    freeze_time(JULY_15)
    world = fee_world(db)
    from tests.factories import make_class

    seven = make_class(db, world.cast.school, name="7", subjects=[world.math])
    created = client.post(
        "/api/v1/fee-items",
        json={
            "class_id": str(seven.id),
            "scope": "SUBJECT",
            "subject_id": str(world.math.id),
            "monthly_amount_paise": 35000,
            "effective_from_month": "2026-04-01",
        },
        headers=world.hm,
    )
    assert created.status_code == 201, created.text
    assert created.json()["name"] == "Mathematics"
    items = client.get(
        "/api/v1/fee-items", params={"class_id": str(world.cls.id)}, headers=world.hm
    )
    amounts = {i["name"]: i["monthly_amount_paise"] for i in items.json()}
    assert amounts == {"Mathematics": 30000, "English": 20000, "Science": 40000}

    overlap = client.post(
        "/api/v1/fee-items",
        json={
            "class_id": str(seven.id),
            "scope": "SUBJECT",
            "subject_id": str(world.math.id),
            "monthly_amount_paise": 1,
            "effective_from_month": "2026-06-01",
        },
        headers=world.hm,
    )
    assert overlap.status_code == 409
    not_first = client.post(
        "/api/v1/fee-items",
        json={
            "class_id": str(seven.id),
            "scope": "CLASS",
            "monthly_amount_paise": 100,
            "effective_from_month": "2026-06-15",
        },
        headers=world.hm,
    )
    assert not_first.status_code == 422


def test_class_wide_fees_add_up(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """Tuition fee + Computer lab may both apply to everyone; the same name twice may not."""
    freeze_time(JULY_15)
    world = fee_world(db, class_fee=500)  # "Tuition fee" ₹500 for everyone

    def add(name: str, rupees: int) -> int:
        response = client.post(
            "/api/v1/fee-items",
            json={
                "class_id": str(world.cls.id),
                "scope": "CLASS",
                "name": name,
                "monthly_amount_paise": rupees * 100,
                "effective_from_month": "2026-07-01",
            },
            headers=world.hm,
        )
        return response.status_code

    assert add("Computer lab", 150) == 201
    duplicate = client.post(
        "/api/v1/fee-items",
        json={
            "class_id": str(world.cls.id),
            "scope": "CLASS",
            "name": " tuition FEE ",
            "monthly_amount_paise": 100,
            "effective_from_month": "2026-07-01",
        },
        headers=world.hm,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "FEE_ITEM_OVERLAP"
    assert duplicate.json()["error"]["details"]["existing_name"] == "Tuition fee"

    created = make_student(
        db, world.cast.school, world.cls, subjects=[world.math], join_date=date(2026, 7, 1)
    )
    july = by_month(ledger(client, world, created.student.id))["2026-07"]
    # Tuition 500 + Computer lab 150 + Math 300.
    assert july["final_amount_paise"] == 95000
    assert {line["description"] for line in july["lines"]} == {
        "Tuition fee",
        "Computer lab",
        "Mathematics",
    }


def test_monthly_fee_depends_on_subjects(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """FEE-02: Math only / Math+Eng / Math+Eng+Sci -> 300 / 500 / 900."""
    freeze_time(JULY_15)
    world = fee_world(db)
    combos = [[world.math], [world.math, world.eng], [world.math, world.eng, world.sci]]
    students = [
        make_student(
            db,
            world.cast.school,
            world.cls,
            full_name=f"Kid {i}",
            subjects=subs,
            join_date=date(2026, 7, 1),
        )
        for i, subs in enumerate(combos)
    ]
    expected = [30000, 50000, 90000]
    for created, amount in zip(students, expected, strict=True):
        july = by_month(ledger(client, world, created.student.id))["2026-07"]
        assert july["final_amount_paise"] == amount
        assert july["status"] == "DUE"
        assert sum(line["amount_paise"] for line in july["lines"]) == amount


def test_class_wide_item_plus_taken_subjects(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """FEE-03"""
    freeze_time(JULY_15)
    world = fee_world(db, class_fee=1000)
    created = make_student(
        db, world.cast.school, world.cls, subjects=[world.eng], join_date=date(2026, 7, 1)
    )
    july = by_month(ledger(client, world, created.student.id))["2026-07"]
    assert july["final_amount_paise"] == 120000
    assert {line["description"] for line in july["lines"]} == {"Tuition fee", "English"}


def test_fee_change_applies_from_its_month_only(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """FEE-04: old months unchanged; new amount from the effective month."""
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(
        db, world.cast.school, world.cls, subjects=[world.math], join_date=date(2026, 7, 1)
    )
    sid = created.student.id
    ledger(client, world, sid)  # July generated at ₹300
    math_item = next(
        i
        for i in client.get("/api/v1/fee-items", headers=world.hm).json()
        if i["name"] == "Mathematics"
    )

    revised = client.post(
        "/api/v1/fee-items",
        json={
            "class_id": str(world.cls.id),
            "scope": "SUBJECT",
            "subject_id": str(world.math.id),
            "monthly_amount_paise": 35000,
            "effective_from_month": "2026-08-01",
            "replaces_id": math_item["id"],
        },
        headers=world.hm,
    )
    assert revised.status_code == 201, revised.text
    freeze_time(datetime(2026, 8, 2, 6, 0, tzinfo=UTC))
    months = by_month(ledger(client, world, sid))
    assert months["2026-07"]["final_amount_paise"] == 30000
    assert months["2026-08"]["final_amount_paise"] == 35000
    history = client.get(
        "/api/v1/fee-items", params={"include_closed": True}, headers=world.hm
    ).json()
    old = next(i for i in history if i["id"] == math_item["id"])
    assert old["effective_to_month"] == "2026-07-01"


def test_subject_added_mid_month_starts_next_month(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """FEE-05"""
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(
        db, world.cast.school, world.cls, subjects=[world.math], join_date=date(2026, 7, 1)
    )
    sid = created.student.id
    ledger(client, world, sid)
    client.post(
        f"/api/v1/students/{sid}/subjects",
        json={"subject_ids": [str(world.math.id), str(world.sci.id)]},
        headers=world.hm,
    )
    assert by_month(ledger(client, world, sid))["2026-07"]["final_amount_paise"] == 30000
    freeze_time(datetime(2026, 8, 1, 1, 0, tzinfo=UTC))
    assert by_month(ledger(client, world, sid))["2026-08"]["final_amount_paise"] == 70000


def test_joining_on_the_20th_gets_the_full_month_and_hm_can_override(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """FEE-06 + FEE-08"""
    freeze_time(datetime(2026, 7, 20, 6, 0, tzinfo=UTC))
    world = fee_world(db)
    created = make_student(
        db,
        world.cast.school,
        world.cls,
        subjects=[world.math, world.eng],
        join_date=date(2026, 7, 20),
    )
    july = by_month(ledger(client, world, created.student.id))["2026-07"]
    assert july["final_amount_paise"] == 50000

    no_reason = client.patch(
        f"/api/v1/dues/{july['id']}/override",
        json={"final_amount_paise": 25000, "reason": ""},
        headers=world.hm,
    )
    assert no_reason.status_code == 422
    by_teacher = client.patch(
        f"/api/v1/dues/{july['id']}/override",
        json={"final_amount_paise": 25000, "reason": "Joined mid-month"},
        headers=world.cast.headers(Role.TEACHER),
    )
    assert by_teacher.status_code == 403
    half = client.patch(
        f"/api/v1/dues/{july['id']}/override",
        json={"final_amount_paise": 25000, "reason": "Joined mid-month"},
        headers=world.hm,
    )
    assert half.status_code == 200
    assert half.json()["final_amount_paise"] == 25000
    assert half.json()["computed_amount_paise"] == 50000
    due = db.scalar(select(FeeDue).where(FeeDue.id == half.json()["id"]))
    assert due is not None
    assert due.overridden_by == world.cast.headmaster.id
    assert due.override_reason == "Joined mid-month"
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "OVERRIDE"))
    assert entry is not None
    assert entry.before == {"final_amount_paise": 50000, "override_reason": None}


def test_leaving_stops_dues_after_the_leaving_month(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """FEE-07"""
    freeze_time(datetime(2026, 6, 10, 6, 0, tzinfo=UTC))
    world = fee_world(db)
    created = make_student(db, world.cast.school, world.cls, subjects=[world.math], join_date=APRIL)
    sid = created.student.id
    client.post(f"/api/v1/students/{sid}/dues/generate-from-join", headers=world.hm)
    client.post(
        f"/api/v1/students/{sid}/leave", json={"leave_date": "2026-06-20"}, headers=world.hm
    )
    for month in ("2026-07", "2026-08"):
        freeze_time(datetime(int(month[:4]), int(month[5:]), 2, 6, 0, tzinfo=UTC))
        client.post("/api/v1/internal/jobs/generate-dues", headers=JOB)
    months = by_month(ledger(client, world, sid))
    assert sorted(months) == ["2026-04", "2026-05", "2026-06"]
    last = months["2026-06"]
    edited = client.patch(
        f"/api/v1/dues/{last['id']}/override",
        json={"final_amount_paise": 15000, "reason": "Left on the 20th"},
        headers=world.hm,
    )
    assert edited.status_code == 200


def test_generation_is_idempotent(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """FEE-09 / OPS-03: the dues job twice for the same month -> no duplicates."""
    freeze_time(JULY_15)
    world = fee_world(db)
    for i in range(3):
        make_student(
            db,
            world.cast.school,
            world.cls,
            full_name=f"Kid {i}",
            subjects=[world.math],
            join_date=APRIL,
        )
    first = client.post(
        "/api/v1/internal/jobs/generate-dues", params={"month": "2026-07"}, headers=JOB
    )
    second = client.post(
        "/api/v1/internal/jobs/generate-dues", params={"month": "2026-07"}, headers=JOB
    )
    assert first.status_code == 200
    assert first.json()["schools"] == [{"school_code": "SVS", "count": 3}]
    assert second.json()["schools"] == [{"school_code": "SVS", "count": 0}]
    assert len(db.scalars(select(FeeDue).where(FeeDue.month == date(2026, 7, 1))).all()) == 3
    future = client.post(
        "/api/v1/internal/jobs/generate-dues", params={"month": "2026-09"}, headers=JOB
    )
    assert future.status_code == 422
    assert client.post("/api/v1/internal/jobs/generate-dues").status_code == 401


def test_backdated_join_needs_explicit_backfill(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """FEE-10: no silent dues for past months; the HM must press 'Generate from join month'."""
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(db, world.cast.school, world.cls, subjects=[world.math], join_date=APRIL)
    sid = created.student.id
    data = ledger(client, world, sid)
    assert sorted(by_month(data)) == ["2026-07"]
    assert data["missing_months"] == ["2026-04", "2026-05", "2026-06"]

    backfilled = client.post(f"/api/v1/students/{sid}/dues/generate-from-join", headers=world.hm)
    assert backfilled.status_code == 200
    assert [r["month"] for r in backfilled.json()] == ["2026-04", "2026-05", "2026-06"]
    data = ledger(client, world, sid)
    assert sorted(by_month(data)) == ["2026-04", "2026-05", "2026-06", "2026-07"]
    assert data["missing_months"] == []
    assert data["total_pending_paise"] == 4 * 30000


def test_zero_amount_month_gets_a_paid_row(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """D-027: a month with nothing to charge still appears, as ₹0 PAID."""
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(
        db, world.cast.school, world.cls, subjects=[], join_date=date(2026, 7, 1)
    )
    july = by_month(ledger(client, world, created.student.id))["2026-07"]
    assert july["final_amount_paise"] == 0
    assert july["status"] == "PAID"


def test_student_cannot_read_another_students_dues(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """AUTH-08: 404, no data leaked."""
    freeze_time(JULY_15)
    world = fee_world(db)
    mine = make_student(
        db, world.cast.school, world.cls, full_name="Mine Kid", subjects=[world.math]
    )
    other = make_student(
        db, world.cast.school, world.cls, full_name="Other Kid", subjects=[world.math]
    )
    from app.modules.users.models import User

    login = db.scalar(select(User).where(User.phone == mine.login_phone, User.role == Role.STUDENT))
    assert login is not None
    login.must_change_secret = False
    db.commit()
    headers = auth_headers(login)
    assert (
        client.get(f"/api/v1/students/{mine.student.id}/dues", headers=headers).status_code == 200
    )
    response = client.get(f"/api/v1/students/{other.student.id}/dues", headers=headers)
    assert response.status_code == 404
    assert "Other Kid" not in response.text
    for path in ("payments", "dues"):
        assert (
            client.get(f"/api/v1/students/{other.student.id}/{path}", headers=headers).status_code
            == 404
        )

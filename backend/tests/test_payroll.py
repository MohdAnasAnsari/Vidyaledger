"""Teacher payment records (brief §8.10; tracker PAYT-01..03)."""

from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.modules.notifications.models import Notification
from app.modules.users.models import Role
from tests.factories import auth_headers, make_school_set, make_user

JULY_15 = datetime(2026, 7, 15, 6, 0, tzinfo=UTC)
URL = "/api/v1/teacher-payments"


def _pay(client: TestClient, hm: dict[str, str], teacher_id: Any, rupees: int, **extra: Any) -> Any:
    body = {
        "teacher_id": str(teacher_id),
        "for_month": "2026-07",
        "amount_paise": rupees * 100,
        "paid_on": "2026-07-10",
        **extra,
    }
    return client.post(URL, json=body, headers=hm)


def test_hm_records_payments_and_teachers_see_only_their_own(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """PAYT-01 + PAYT-02."""
    freeze_time(JULY_15)
    cast = make_school_set(db)
    other_teacher = make_user(db, cast.school, Role.TEACHER, full_name="Second Teacher")
    hm = cast.headers(Role.HEADMASTER)

    advance = _pay(client, hm, cast.teacher.id, 5000, note="Advance", mode="UPI")
    assert advance.status_code == 201, advance.text
    assert advance.json()["teacher_name"] == "Teacher SVS"
    assert advance.json()["recorded_by_name"] == "HM SVS"
    assert advance.json()["mode"] == "UPI"
    balance = _pay(client, hm, cast.teacher.id, 10000, paid_on="2026-07-14")
    assert balance.status_code == 201
    theirs = _pay(client, hm, other_teacher.id, 12000)
    assert theirs.status_code == 201
    june = _pay(client, hm, cast.teacher.id, 15000, for_month="2026-06", paid_on="2026-06-30")
    assert june.status_code == 201

    mine = client.get(URL, headers=cast.headers(Role.TEACHER)).json()
    assert mine["total"] == 3
    assert {p["teacher_id"] for p in mine["items"]} == {str(cast.teacher.id)}
    assert [p["paid_on"] for p in mine["items"]] == ["2026-07-14", "2026-07-10", "2026-06-30"]
    assert mine["months"] == [
        {"month": "2026-07-01", "total_paise": 1_500_000, "count": 2},
        {"month": "2026-06-01", "total_paise": 1_500_000, "count": 1},
    ]
    assert mine["total_paise"] == 3_000_000

    teacher = cast.headers(Role.TEACHER)
    assert client.get(f"{URL}/{theirs.json()['id']}", headers=teacher).status_code == 404
    assert (
        client.get(URL, params={"teacher_id": str(other_teacher.id)}, headers=teacher).status_code
        == 404
    )
    assert client.get(f"{URL}/{advance.json()['id']}", headers=teacher).status_code == 200

    everyone = client.get(URL, headers=hm).json()
    assert everyone["total"] == 4
    one = client.get(URL, params={"teacher_id": str(other_teacher.id)}, headers=hm).json()
    assert [p["amount_paise"] for p in one["items"]] == [1_200_000]
    assert client.get(URL, params={"year": 2025}, headers=hm).json()["total"] == 0

    inbox = db.scalars(select(Notification).where(Notification.user_id == cast.teacher.id)).all()
    assert any(n.type == "TEACHER_PAYMENT" and "₹5,000.00" in n.body for n in inbox)
    assert db.scalar(
        select(AuditLog).where(
            AuditLog.entity_type == "teacher_payment", AuditLog.action == "CREATE"
        )
    )


def test_only_the_hm_records_and_inputs_are_checked(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    cast = make_school_set(db)
    hm = cast.headers(Role.HEADMASTER)
    assert _pay(client, cast.headers(Role.TEACHER), cast.teacher.id, 100).status_code == 403
    assert client.get(URL, headers=cast.headers(Role.STUDENT)).status_code == 403
    future = _pay(client, hm, cast.teacher.id, 100, paid_on="2026-07-16")
    assert future.status_code == 422
    assert future.json()["error"]["code"] == "PAID_ON_FUTURE"
    assert _pay(client, hm, cast.headmaster.id, 100).status_code == 404  # not a teacher
    assert _pay(client, hm, cast.teacher.id, 0).status_code == 422
    assert _pay(client, hm, cast.teacher.id, 100, for_month="2026-13").status_code == 422


def test_hm_voids_a_payment_and_totals_follow(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """PAYT-03."""
    freeze_time(JULY_15)
    cast = make_school_set(db)
    hm = cast.headers(Role.HEADMASTER)
    first = _pay(client, hm, cast.teacher.id, 5000).json()
    _pay(client, hm, cast.teacher.id, 7000)

    short = client.post(f"{URL}/{first['id']}/void", json={"reason": "x"}, headers=hm)
    assert short.status_code == 422
    teacher_void = client.post(
        f"{URL}/{first['id']}/void",
        json={"reason": "Entered twice"},
        headers=auth_headers(cast.teacher),
    )
    assert teacher_void.status_code == 403
    voided = client.post(f"{URL}/{first['id']}/void", json={"reason": "Entered twice"}, headers=hm)
    assert voided.status_code == 200
    assert voided.json()["status"] == "VOID"
    assert voided.json()["void_reason"] == "Entered twice"
    again = client.post(f"{URL}/{first['id']}/void", json={"reason": "Again"}, headers=hm)
    assert again.status_code == 409

    listing = client.get(URL, headers=cast.headers(Role.TEACHER)).json()
    assert listing["total"] == 2  # void rows stay visible
    assert listing["months"] == [{"month": "2026-07-01", "total_paise": 700_000, "count": 1}]
    assert db.scalar(
        select(AuditLog).where(AuditLog.entity_type == "teacher_payment", AuditLog.action == "VOID")
    )


def test_payroll_flag_and_other_schools(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    cast = make_school_set(db)
    other = make_school_set(db, "BBB")
    hm = cast.headers(Role.HEADMASTER)
    paid = _pay(client, hm, cast.teacher.id, 100).json()
    assert (
        client.get(f"{URL}/{paid['id']}", headers=other.headers(Role.HEADMASTER)).status_code == 404
    )
    assert _pay(client, other.headers(Role.HEADMASTER), cast.teacher.id, 100).status_code == 404

    client.patch("/api/v1/feature-flags", json={"flags": {"payroll": False}}, headers=hm)
    off = client.get(URL, headers=hm)
    assert off.status_code == 403
    assert off.json()["error"]["code"] == "FEATURE_DISABLED"

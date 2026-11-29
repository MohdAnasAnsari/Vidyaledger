"""Payments (brief §8.4; tracker PAY-01..PAY-08, AUTH-09)."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.main import create_app
from app.modules.invoices.models import Invoice
from app.modules.payments.models import Payment
from app.modules.users.models import Role
from tests.factories import make_student
from tests.money_helpers import APRIL, JULY_15, FeeWorld, by_month, fee_world, ledger, pay


def _student_with_months(client: TestClient, world: FeeWorld, db: Session):  # type: ignore[no-untyped-def]
    """Math-only student (₹300/month) with April..July dues."""
    created = make_student(db, world.cast.school, world.cls, subjects=[world.math], join_date=APRIL)
    sid = created.student.id
    client.post(f"/api/v1/students/{sid}/dues/generate-from-join", headers=world.hm)
    return sid


def test_cash_payment_for_the_oldest_month(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """PAY-01"""
    freeze_time(JULY_15)
    world = fee_world(db)
    sid = _student_with_months(client, world, db)

    response = pay(client, world, sid, 300)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["mode"] == "CASH"
    assert [a["month"] for a in body["allocations"]] == ["2026-04-01"]
    assert body["invoice"]["invoice_no"] == "SVS/2026-27/000001"
    months = by_month(ledger(client, world, sid))
    assert months["2026-04"]["status"] == "PAID"
    assert months["2026-05"]["status"] == "DUE"
    assert ledger(client, world, sid)["total_pending_paise"] == 3 * 30000


def test_partial_payment(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """PAY-02"""
    freeze_time(JULY_15)
    world = fee_world(db)
    sid = _student_with_months(client, world, db)
    pay(client, world, sid, 120)
    april = by_month(ledger(client, world, sid))["2026-04"]
    assert april["status"] == "PARTIAL"
    assert april["paid_amount_paise"] == 12000
    assert april["outstanding_paise"] == 18000


def test_one_payment_covers_three_months_fifo(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """PAY-03"""
    freeze_time(JULY_15)
    world = fee_world(db)
    sid = _student_with_months(client, world, db)
    body = pay(client, world, sid, 900).json()
    assert [a["month"][:7] for a in body["allocations"]] == ["2026-04", "2026-05", "2026-06"]
    months = by_month(ledger(client, world, sid))
    assert [months[m]["status"] for m in ("2026-04", "2026-05", "2026-06", "2026-07")] == [
        "PAID",
        "PAID",
        "PAID",
        "DUE",
    ]


def test_overpayment_becomes_credit_and_is_used_next_month(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """PAY-04"""
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(
        db, world.cast.school, world.cls, subjects=[world.math], join_date=date(2026, 7, 1)
    )
    sid = created.student.id
    ledger(client, world, sid)  # July: ₹300 due
    body = pay(client, world, sid, 500).json()
    assert body["unallocated_paise"] == 20000
    data = ledger(client, world, sid)
    assert data["credit_paise"] == 20000
    assert data["total_pending_paise"] == 0

    freeze_time(datetime(2026, 8, 1, 2, 0, tzinfo=UTC))
    client.post(
        "/api/v1/internal/jobs/generate-dues", headers={"X-Job-Token": "dev-only-job-token"}
    )
    data = ledger(client, world, sid)
    august = by_month(data)["2026-08"]
    assert august["paid_amount_paise"] == 20000
    assert august["status"] == "PARTIAL"
    assert data["credit_paise"] == 0


def test_double_tap_creates_one_payment(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """PAY-05: same Idempotency-Key -> the original payment, never a duplicate."""
    freeze_time(JULY_15)
    world = fee_world(db)
    sid = _student_with_months(client, world, db)
    key = uuid.uuid4().hex
    first = pay(client, world, sid, 300, key=key)
    second = pay(client, world, sid, 300, key=key)
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    assert db.scalar(select(func.count()).select_from(Payment)) == 1
    missing = client.post(
        f"/api/v1/students/{sid}/payments",
        json={"amount_paise": 100, "paid_on": "2026-07-15"},
        headers=world.hm,
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_bad_amounts_and_dates_are_rejected(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """PAY-06 + typo guard."""
    freeze_time(JULY_15)
    world = fee_world(db)
    sid = _student_with_months(client, world, db)
    future = pay(client, world, sid, 300, paid_on="2026-07-16")
    assert future.status_code == 422
    assert future.json()["error"]["code"] == "PAID_ON_FUTURE"
    assert pay(client, world, sid, 0).status_code == 422
    assert pay(client, world, sid, -5).status_code == 422

    huge = pay(client, world, sid, 12001)  # > 10 x ₹1200 pending
    assert huge.status_code == 422
    assert huge.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert huge.json()["error"]["details"]["pending_paise"] == 120000
    assert pay(client, world, sid, 12001, confirm_large_amount=True).status_code == 201


def test_selected_months_only(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    world = fee_world(db)
    sid = _student_with_months(client, world, db)
    body = pay(client, world, sid, 300, months=["2026-06"]).json()
    assert [a["month"][:7] for a in body["allocations"]] == ["2026-06"]
    paid = pay(client, world, sid, 300, months=["2026-06"])
    assert paid.status_code == 422
    assert paid.json()["error"]["code"] == "MONTH_NOT_PAYABLE"


def test_void_reverses_allocations_and_never_reuses_the_number(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """PAY-07"""
    freeze_time(JULY_15)
    world = fee_world(db)
    sid = _student_with_months(client, world, db)
    first = pay(client, world, sid, 600).json()

    no_reason = client.post(
        f"/api/v1/payments/{first['id']}/void", json={"reason": ""}, headers=world.hm
    )
    assert no_reason.status_code == 422
    voided = client.post(
        f"/api/v1/payments/{first['id']}/void", json={"reason": "Counted twice"}, headers=world.hm
    )
    assert voided.status_code == 200, voided.text
    assert voided.json()["status"] == "VOID"
    assert voided.json()["invoice"]["status"] == "VOID"
    months = by_month(ledger(client, world, sid))
    assert months["2026-04"]["status"] == "DUE"
    assert months["2026-05"]["status"] == "DUE"
    again = client.post(
        f"/api/v1/payments/{first['id']}/void", json={"reason": "x2x"}, headers=world.hm
    )
    assert again.status_code == 409

    second = pay(client, world, sid, 300).json()
    assert second["invoice"]["invoice_no"] == "SVS/2026-27/000002"


def test_parallel_payments_get_sequential_invoice_numbers(db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """PAY-08: 20 payments at once -> all succeed, numbers 1..20, no gaps or duplicates."""
    freeze_time(JULY_15)
    world = fee_world(db)
    students = [
        make_student(
            db,
            world.cast.school,
            world.cls,
            full_name=f"Kid {i}",
            subjects=[world.math],
            join_date=date(2026, 7, 1),
        ).student.id
        for i in range(20)
    ]
    app = create_app()

    def submit(student_id: uuid.UUID) -> int:
        with TestClient(app) as client:
            return pay(client, world, student_id, 300, confirm_large_amount=True).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(submit, students))

    assert codes == [201] * 20
    sequences = sorted(db.scalars(select(Invoice.sequence)))
    assert sequences == list(range(1, 21))


def test_teacher_cannot_record_or_void_payments(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """AUTH-09"""
    freeze_time(JULY_15)
    world = fee_world(db)
    sid = _student_with_months(client, world, db)
    teacher = world.cast.headers(Role.TEACHER)
    assert pay(client, world, sid, 300, headers=teacher).status_code == 403
    paid = pay(client, world, sid, 300).json()
    void = client.post(
        f"/api/v1/payments/{paid['id']}/void", json={"reason": "nope"}, headers=teacher
    )
    assert void.status_code == 403
    listed = client.get(f"/api/v1/students/{sid}/payments", headers=teacher)
    assert listed.status_code == 200  # read-only view is allowed

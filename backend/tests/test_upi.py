"""'Pay via UPI' link and payment claims (brief §8.6; tracker INV-07)."""

from datetime import date
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.notifications.models import Notification
from app.modules.payments.models import Payment
from app.modules.students.service import CreatedStudent
from app.modules.users.models import Role
from tests.factories import make_student, parent_headers
from tests.money_helpers import JULY_15, FeeWorld, by_month, fee_world, ledger

APRIL = date(2026, 4, 1)


def _setup(client: TestClient, db: Session) -> tuple[FeeWorld, CreatedStudent, dict[str, str]]:
    w = fee_world(db)
    kid = make_student(
        db,
        w.cast.school,
        w.cls,
        full_name="Aarav Sharma",
        subjects=[w.math, w.eng, w.sci],
        join_date=date(2026, 7, 1),
    )
    flags = client.patch(
        "/api/v1/feature-flags", json={"flags": {"upi_pay_link": True}}, headers=w.hm
    )
    assert flags.status_code == 200, flags.text
    return w, kid, parent_headers(db, kid)


def _claim(
    client: TestClient, kid: CreatedStudent, family: dict[str, str], ref: str, **extra: object
) -> Response:
    body = {"amount_paise": 90_000, "reference": ref, "paid_on": "2026-07-14", **extra}
    return client.post(
        f"/api/v1/students/{kid.student.id}/payment-claims", json=body, headers=family
    )


def test_pay_link_needs_the_flag_and_a_upi_id(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    w, kid, family = _setup(client, db)
    url = f"/api/v1/students/{kid.student.id}/upi-intent"

    missing = client.get(url, headers=family)
    assert missing.status_code == 409
    assert missing.json()["error"]["code"] == "UPI_NOT_CONFIGURED"
    client.patch("/api/v1/settings", json={"upi_vpa": "school@okaxis"}, headers=w.hm)

    link = client.get(url, params={"month": "2026-07"}, headers=family)
    assert link.status_code == 200, link.text
    data = link.json()
    assert data["amount_paise"] == 90_000
    parsed = urlparse(data["uri"])
    assert parsed.scheme == "upi"
    query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    assert query == {
        "pa": "school@okaxis",
        "pn": "School SVS",
        "am": "900.00",
        "cu": "INR",
        "tn": data["note"],
    }
    roll = kid.student.roll_no
    assert data["note"] == (f"6-A-R{roll}-2026-07" if roll is not None else "6-A-Aarav-2026-07")

    other = make_student(db, w.cast.school, w.cls, full_name="Someone Else")
    assert (
        client.get(f"/api/v1/students/{other.student.id}/upi-intent", headers=family).status_code
        == 404
    )
    nothing = client.get(url, params={"month": "2026-05"}, headers=family)
    assert nothing.status_code == 422
    assert nothing.json()["error"]["code"] == "NOTHING_TO_PAY"

    client.patch("/api/v1/feature-flags", json={"flags": {"upi_pay_link": False}}, headers=w.hm)
    off = client.get(url, headers=family)
    assert off.status_code == 403
    assert off.json()["error"]["code"] == "FEATURE_DISABLED"


def test_claim_then_hm_approves_into_a_real_payment(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    w, kid, family = _setup(client, db)

    claim = _claim(client, kid, family, "4123 5678 9012", months=["2026-07"])
    assert claim.status_code == 201, claim.text
    body = claim.json()
    assert body["status"] == "PENDING"
    assert body["reference"] == "412356789012"
    hm_inbox = db.scalars(
        select(Notification).where(Notification.user_id == w.cast.headmaster.id)
    ).all()
    assert any(n.type == "PAYMENT_CLAIM" for n in hm_inbox)

    duplicate = _claim(client, kid, family, "412356789012")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "DUPLICATE_REFERENCE"
    staff = _claim(client, kid, w.hm, "999988887777")
    assert staff.status_code == 403
    assert _claim(client, kid, family, "12ab").status_code == 422  # too short
    assert _claim(client, kid, family, "777766665555", paid_on="2026-07-16").status_code == 422

    pending = client.get("/api/v1/payment-claims", params={"status": "PENDING"}, headers=w.hm)
    assert pending.json()["total"] == 1
    assert pending.json()["items"][0]["student_name"] == "Aarav Sharma"
    assert (
        client.get("/api/v1/payment-claims", headers=w.cast.headers(Role.TEACHER)).status_code
        == 403
    )

    approved = client.post(f"/api/v1/payment-claims/{body['id']}/approve", json={}, headers=w.hm)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    payment = db.get(Payment, approved.json()["payment_id"])
    assert payment is not None
    assert payment.mode.value == "UPI"
    assert payment.reference == "412356789012"
    assert payment.paid_on == date(2026, 7, 14)
    assert by_month(ledger(client, w, kid.student.id))["2026-07"]["status"] == "PAID"

    again = client.post(f"/api/v1/payment-claims/{body['id']}/approve", json={}, headers=w.hm)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "CLAIM_DECIDED"
    # The UTR now belongs to a real payment: it can't be claimed again.
    assert _claim(client, kid, family, "412356789012").status_code == 409

    mine = client.get(f"/api/v1/students/{kid.student.id}/payment-claims", headers=family).json()
    assert [c["status"] for c in mine] == ["APPROVED"]


def test_hm_rejects_a_claim_and_the_family_is_told(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    w, kid, family = _setup(client, db)
    claim = _claim(client, kid, family, "555566667777").json()
    short = client.post(
        f"/api/v1/payment-claims/{claim['id']}/reject", json={"reason": "no"}, headers=w.hm
    )
    assert short.status_code == 422
    rejected = client.post(
        f"/api/v1/payment-claims/{claim['id']}/reject",
        json={"reason": "Not in the bank statement"},
        headers=w.hm,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    family_inbox = db.scalars(
        select(Notification).where(Notification.type == "PAYMENT_CLAIM_REJECTED")
    ).all()
    assert len(family_inbox) == 1
    assert "Not in the bank statement" in family_inbox[0].body
    # A rejected reference may be submitted again (typo fixed, money arrived late, ...).
    assert _claim(client, kid, family, "555566667777").status_code == 201
    assert by_month(ledger(client, w, kid.student.id))["2026-07"]["status"] == "DUE"


def test_families_see_only_their_own_claims(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    w, kid, family = _setup(client, db)
    _claim(client, kid, family, "123412341234")
    other = make_student(db, w.cast.school, w.cls, full_name="Other Kid", join_date=APRIL)
    other_family = parent_headers(db, other)
    url = f"/api/v1/students/{kid.student.id}/payment-claims"
    assert client.get(url, headers=other_family).status_code == 404
    assert _claim(client, kid, other_family, "999911112222").status_code == 404
    assert client.get(url, headers=w.cast.headers(Role.TEACHER)).status_code == 200

"""Shared setup for fee/payment/invoice tests: class 6-A with Math ₹300, English ₹200,
Science ₹400 per month (the brief's example), clock frozen in July 2026."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from app.modules.academics.models import SchoolClass, Subject
from app.modules.users.models import Role
from tests.factories import SchoolSet, make_class, make_fee_item, make_school_set, make_subject

JULY_15 = datetime(2026, 7, 15, 6, 0, tzinfo=UTC)
APRIL = date(2026, 4, 1)


@dataclass
class FeeWorld:
    cast: SchoolSet
    cls: SchoolClass
    math: Subject
    eng: Subject
    sci: Subject

    @property
    def hm(self) -> dict[str, str]:
        return self.cast.headers(Role.HEADMASTER)


def fee_world(db: Session, code: str = "SVS", *, class_fee: int | None = None) -> FeeWorld:
    cast = make_school_set(db, code)
    math = make_subject(db, cast.school, "MATH", "Mathematics")
    eng = make_subject(db, cast.school, "ENG", "English")
    sci = make_subject(db, cast.school, "SCI", "Science")
    cls = make_class(db, cast.school, subjects=[math, eng, sci])
    make_fee_item(db, cls, 300, subject=math)
    make_fee_item(db, cls, 200, subject=eng)
    make_fee_item(db, cls, 400, subject=sci)
    if class_fee is not None:
        make_fee_item(db, cls, class_fee, name="Tuition fee")
    return FeeWorld(cast, cls, math, eng, sci)


def pay(
    client: TestClient,
    world: FeeWorld,
    student_id: uuid.UUID,
    rupees: float,
    *,
    key: str | None = None,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> Response:
    body: dict[str, Any] = {"amount_paise": round(rupees * 100), "paid_on": "2026-07-15"}
    body.update(extra)
    return client.post(
        f"/api/v1/students/{student_id}/payments",
        json=body,
        headers={**(headers or world.hm), "Idempotency-Key": key or uuid.uuid4().hex},
    )


def ledger(client: TestClient, world: FeeWorld, student_id: uuid.UUID) -> dict[str, Any]:
    response = client.get(f"/api/v1/students/{student_id}/dues", headers=world.hm)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def by_month(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {d["month"][:7]: d for d in data["dues"]}

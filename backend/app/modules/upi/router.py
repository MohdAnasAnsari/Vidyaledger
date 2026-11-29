import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core import clock
from app.core.db import DbSession
from app.core.pagination import Page, Paging
from app.modules.invoices import service as invoices_service
from app.modules.notifications import service as notifications_service
from app.modules.upi import service
from app.modules.upi.models import ClaimStatus, PaymentClaim
from app.modules.users import service as users_service
from app.modules.users.deps import AuthUser, FamilyUser, HeadmasterUser, require_feature

router = APIRouter(tags=["upi"], dependencies=[Depends(require_feature("upi_pay_link"))])

MonthStr = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


class UpiIntentOut(BaseModel):
    uri: str
    vpa: str
    payee_name: str
    amount_paise: int
    note: str
    month: date | None


class ClaimIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_paise: Annotated[int, Field(gt=0, le=100_000_000)]
    # UTR / UPI reference: 6-30 letters or digits (spaces are ignored).
    reference: Annotated[str, Field(min_length=6, max_length=40, pattern=r"^[A-Za-z0-9 ]+$")]
    paid_on: date
    months: list[MonthStr] = Field(default_factory=list, max_length=24)
    note: Annotated[str, Field(max_length=300)] | None = None


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Defaults: the claimed amount and months. `months: []` means oldest pending first.
    amount_paise: Annotated[int, Field(gt=0, le=100_000_000)] | None = None
    months: list[MonthStr] | None = Field(default=None, max_length=24)


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, Field(min_length=3, max_length=300)]


class ClaimOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str | None
    roll_no: int | None
    amount_paise: int
    reference: str
    paid_on: date
    months: list[str]
    note: str | None
    status: ClaimStatus
    claimed_by_name: str | None
    decided_by_name: str | None
    decided_at: datetime | None
    reject_reason: str | None
    payment_id: uuid.UUID | None
    created_at: datetime


def _out(session: Session, claims: list[PaymentClaim]) -> list[ClaimOut]:
    students = service.students_by_id(session, {c.student_id for c in claims})
    people = users_service.full_names(
        session,
        {c.claimed_by for c in claims} | {c.decided_by for c in claims if c.decided_by},
    )
    return [
        ClaimOut(
            id=c.id,
            student_id=c.student_id,
            student_name=students[c.student_id].full_name if c.student_id in students else None,
            roll_no=students[c.student_id].roll_no if c.student_id in students else None,
            amount_paise=c.amount_paise,
            reference=c.reference,
            paid_on=c.paid_on,
            months=c.months,
            note=c.note,
            status=c.status,
            claimed_by_name=people.get(c.claimed_by),
            decided_by_name=people.get(c.decided_by) if c.decided_by else None,
            decided_at=c.decided_at,
            reject_reason=c.reject_reason,
            payment_id=c.payment_id,
            created_at=c.created_at,
        )
        for c in claims
    ]


@router.get("/students/{student_id}/upi-intent")
def upi_intent(
    student_id: uuid.UUID,
    user: AuthUser,
    session: DbSession,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None,
) -> UpiIntentOut:
    """`upi://pay` link for one pending month or everything pending (no month)."""
    result = service.intent(session, user, student_id, clock.parse_month(month) if month else None)
    return UpiIntentOut(**result.__dict__)


@router.post("/students/{student_id}/payment-claims", status_code=status.HTTP_201_CREATED)
def create_claim(
    student_id: uuid.UUID,
    data: ClaimIn,
    user: FamilyUser,
    session: DbSession,
    background: BackgroundTasks,
) -> ClaimOut:
    """Families only: 'I have paid'. The HM verifies it against the UPI statement (staff
    record UPI payments directly)."""
    claim = service.create_claim(
        session,
        user,
        student_id,
        service.NewClaim(
            amount_paise=data.amount_paise,
            reference=data.reference,
            paid_on=data.paid_on,
            months=data.months,
            note=data.note,
        ),
    )
    background.add_task(notifications_service.drain_in_background, claim.school_id)
    return _out(session, [claim])[0]


@router.get("/students/{student_id}/payment-claims")
def student_claims(student_id: uuid.UUID, user: AuthUser, session: DbSession) -> list[ClaimOut]:
    return _out(session, service.list_for_student(session, user, student_id))


@router.get("/payment-claims")
def list_claims(
    user: HeadmasterUser,
    session: DbSession,
    paging: Paging,
    status_: Annotated[ClaimStatus | None, Query(alias="status")] = None,
) -> Page[ClaimOut]:
    rows, total = service.listing(session, paging, status_)
    return Page(items=_out(session, rows), page=paging.page, limit=paging.limit, total=total)


@router.post("/payment-claims/{claim_id}/approve")
def approve_claim(
    claim_id: uuid.UUID,
    data: ApproveIn,
    user: HeadmasterUser,
    session: DbSession,
    background: BackgroundTasks,
) -> ClaimOut:
    claim, recorded = service.approve(
        session, user, claim_id, amount_paise=data.amount_paise, months=data.months
    )
    if recorded.created and recorded.invoice is not None:
        background.add_task(
            invoices_service.render_in_background, recorded.invoice.school_id, recorded.invoice.id
        )
        background.add_task(notifications_service.drain_in_background, claim.school_id)
    out = _out(session, [claim])[0]
    session.close()  # free the DB connection before the background render takes its own
    return out


@router.post("/payment-claims/{claim_id}/reject")
def reject_claim(
    claim_id: uuid.UUID,
    data: RejectIn,
    user: HeadmasterUser,
    session: DbSession,
    background: BackgroundTasks,
) -> ClaimOut:
    claim = service.reject(session, user, claim_id, data.reason)
    background.add_task(notifications_service.drain_in_background, claim.school_id)
    return _out(session, [claim])[0]

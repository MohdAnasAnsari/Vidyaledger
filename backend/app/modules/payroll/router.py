import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.db import DbSession
from app.core.pagination import Paging
from app.modules.notifications import service as notifications_service
from app.modules.payments.models import PaymentMode, PaymentStatus
from app.modules.payroll import service
from app.modules.payroll.models import TeacherPayment
from app.modules.users import service as users_service
from app.modules.users.deps import HeadmasterUser, StaffUser, require_feature

router = APIRouter(
    prefix="/teacher-payments",
    tags=["payroll"],
    dependencies=[Depends(require_feature("payroll"))],
)

MonthStr = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


class TeacherPaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teacher_id: uuid.UUID
    for_month: MonthStr
    amount_paise: Annotated[int, Field(gt=0, le=100_000_000)]
    paid_on: date
    mode: PaymentMode = PaymentMode.CASH
    note: Annotated[str, Field(max_length=300)] | None = None


class VoidIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, Field(min_length=3, max_length=300)]


class TeacherPaymentOut(BaseModel):
    id: uuid.UUID
    teacher_id: uuid.UUID
    teacher_name: str | None
    for_month: date
    amount_paise: int
    paid_on: date
    mode: PaymentMode
    note: str | None
    status: PaymentStatus
    void_reason: str | None
    voided_at: datetime | None
    recorded_by_name: str | None
    created_at: datetime


class MonthTotalOut(BaseModel):
    month: date
    total_paise: int
    count: int


class TeacherPaymentList(BaseModel):
    items: list[TeacherPaymentOut]
    page: int
    limit: int
    total: int
    months: list[MonthTotalOut]
    total_paise: int


def _out(session: Session, rows: list[TeacherPayment]) -> list[TeacherPaymentOut]:
    names = users_service.full_names(
        session, {r.teacher_user_id for r in rows} | {r.recorded_by for r in rows}
    )
    return [
        TeacherPaymentOut(
            id=r.id,
            teacher_id=r.teacher_user_id,
            teacher_name=names.get(r.teacher_user_id),
            for_month=r.for_month,
            amount_paise=r.amount_paise,
            paid_on=r.paid_on,
            mode=r.mode,
            note=r.note,
            status=r.status,
            void_reason=r.void_reason,
            voided_at=r.voided_at,
            recorded_by_name=names.get(r.recorded_by),
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("")
def list_payments(
    user: StaffUser,
    session: DbSession,
    paging: Paging,
    teacher_id: uuid.UUID | None = None,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
) -> TeacherPaymentList:
    """HM: everyone (or one teacher). Teacher: own records only; another id is 404."""
    result = service.listing(session, user, paging, teacher_id=teacher_id, year=year)
    return TeacherPaymentList(
        items=_out(session, result.items),
        page=paging.page,
        limit=paging.limit,
        total=result.total,
        months=[
            MonthTotalOut(month=m.month, total_paise=m.total_paise, count=m.count)
            for m in result.months
        ],
        total_paise=result.total_paise,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_payment(
    data: TeacherPaymentIn,
    user: HeadmasterUser,
    session: DbSession,
    background: BackgroundTasks,
) -> TeacherPaymentOut:
    payment = service.create(
        session,
        user.actor,
        service.NewPayment(
            teacher_id=data.teacher_id,
            for_month=date.fromisoformat(f"{data.for_month}-01"),
            amount_paise=data.amount_paise,
            paid_on=data.paid_on,
            mode=data.mode,
            note=data.note,
        ),
    )
    background.add_task(notifications_service.drain_in_background, payment.school_id)
    return _out(session, [payment])[0]


@router.get("/{payment_id}")
def get_payment(payment_id: uuid.UUID, user: StaffUser, session: DbSession) -> TeacherPaymentOut:
    return _out(session, [service.get(session, user, payment_id)])[0]


@router.post("/{payment_id}/void")
def void_payment(
    payment_id: uuid.UUID, data: VoidIn, user: HeadmasterUser, session: DbSession
) -> TeacherPaymentOut:
    return _out(session, [service.void(session, user.actor, payment_id, data.reason)])[0]

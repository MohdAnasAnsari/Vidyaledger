import uuid
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.audit import Actor
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.money import format_inr
from app.core.pagination import PageParams, paginate
from app.core.tenancy import current_tenant
from app.modules.notifications import service as notifications_service
from app.modules.payments.models import PaymentMode, PaymentStatus
from app.modules.payroll.models import TeacherPayment
from app.modules.users.deps import CurrentUser
from app.modules.users.models import Role, User


def _teacher(session: Session, teacher_id: uuid.UUID) -> User:
    teacher = session.scalar(
        select(User).where(
            User.id == teacher_id, User.role == Role.TEACHER, User.deleted_at.is_(None)
        )
    )
    if teacher is None:
        raise NotFound("Teacher not found.")
    return teacher


def get(session: Session, user: CurrentUser, payment_id: uuid.UUID) -> TeacherPayment:
    """Teachers only ever see their own records: anything else is 404 (PAYT-02)."""
    payment = session.get(TeacherPayment, payment_id)
    if payment is None or (user.role is Role.TEACHER and payment.teacher_user_id != user.id):
        raise NotFound("Payment not found.")
    return payment


@dataclass
class NewPayment:
    teacher_id: uuid.UUID
    for_month: date
    amount_paise: int
    paid_on: date
    mode: PaymentMode
    note: str | None


def create(session: Session, actor: Actor, data: NewPayment) -> TeacherPayment:
    teacher = _teacher(session, data.teacher_id)
    if data.paid_on > clock.today_ist():
        raise ValidationFailed("The payment date can't be in the future.", code="PAID_ON_FUTURE")
    school_id = current_tenant(session)
    payment = TeacherPayment(
        school_id=school_id,
        teacher_user_id=teacher.id,
        for_month=clock.month_start(data.for_month),
        amount_paise=data.amount_paise,
        paid_on=data.paid_on,
        mode=data.mode,
        note=data.note,
        recorded_by=actor.user_id,
        created_by=actor.user_id,
    )
    session.add(payment)
    session.flush()
    audit.record(
        session,
        school_id=school_id,
        actor=actor,
        action="CREATE",
        entity_type="teacher_payment",
        entity_id=payment.id,
        after={
            "teacher_id": str(teacher.id),
            "for_month": payment.for_month.isoformat(),
            "amount_paise": payment.amount_paise,
            "paid_on": payment.paid_on.isoformat(),
            "mode": payment.mode.value,
        },
    )
    notifications_service.notify(
        session,
        [teacher.id],
        type="TEACHER_PAYMENT",
        title="Payment recorded",
        body=f"{format_inr(payment.amount_paise)} for {payment.for_month.strftime('%b %Y')}.",
        deep_link="/my-payments",
        payload={"teacher_payment_id": str(payment.id)},
    )
    session.commit()
    return payment


def void(session: Session, actor: Actor, payment_id: uuid.UUID, reason: str) -> TeacherPayment:
    payment = session.scalar(
        select(TeacherPayment).where(TeacherPayment.id == payment_id).with_for_update()
    )
    if payment is None:
        raise NotFound("Payment not found.")
    if payment.status is PaymentStatus.VOID:
        raise Conflict("This payment is already void.", code="ALREADY_VOID")
    payment.status = PaymentStatus.VOID
    payment.void_reason = reason
    payment.voided_by = actor.user_id
    payment.voided_at = clock.utcnow()
    payment.updated_by = actor.user_id
    audit.record(
        session,
        school_id=payment.school_id,
        actor=actor,
        action="VOID",
        entity_type="teacher_payment",
        entity_id=payment.id,
        before={"status": PaymentStatus.ACTIVE.value, "amount_paise": payment.amount_paise},
        after={"status": PaymentStatus.VOID.value, "reason": reason},
    )
    session.commit()
    return payment


@dataclass
class MonthTotal:
    month: date
    total_paise: int = 0
    count: int = 0


@dataclass
class Listing:
    items: list[TeacherPayment]
    total: int
    months: list[MonthTotal] = field(default_factory=list)
    total_paise: int = 0


def _scoped(user: CurrentUser, teacher_id: uuid.UUID | None) -> Select[tuple[TeacherPayment]]:
    stmt = select(TeacherPayment)
    if user.role is Role.TEACHER:
        if teacher_id is not None and teacher_id != user.id:
            raise NotFound("Teacher not found.")
        return stmt.where(TeacherPayment.teacher_user_id == user.id)
    if teacher_id is not None:
        stmt = stmt.where(TeacherPayment.teacher_user_id == teacher_id)
    return stmt


def listing(
    session: Session,
    user: CurrentUser,
    params: PageParams,
    *,
    teacher_id: uuid.UUID | None,
    year: int | None,
) -> Listing:
    """Newest first, plus per-month totals of ACTIVE payments for the same filter."""
    stmt = _scoped(user, teacher_id)
    if year is not None:
        stmt = stmt.where(
            TeacherPayment.for_month >= date(year, 1, 1),
            TeacherPayment.for_month < date(year + 1, 1, 1),
        )
    rows, total = paginate(
        session,
        stmt.order_by(TeacherPayment.paid_on.desc(), TeacherPayment.created_at.desc()),
        params,
    )
    months: dict[date, MonthTotal] = {}
    for month, amount in session.execute(
        stmt.where(TeacherPayment.status == PaymentStatus.ACTIVE)
        .with_only_columns(TeacherPayment.for_month, TeacherPayment.amount_paise)
        .order_by(None)
    ):
        bucket = months.setdefault(month, MonthTotal(month))
        bucket.total_paise += amount
        bucket.count += 1
    ordered = sorted(months.values(), key=lambda m: m.month, reverse=True)
    return Listing(rows, total, ordered, sum(m.total_paise for m in ordered))

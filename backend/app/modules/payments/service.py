"""Recording and voiding payments (brief §8.4). HEADMASTER only (enforced in the router)."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.audit import Actor
from app.core.errors import AppError, Conflict, NotFound, ValidationFailed
from app.core.money import format_inr
from app.core.tenancy import current_tenant
from app.modules.fees import service as fees_service
from app.modules.fees.models import FeeDue
from app.modules.invoices import service as invoices_service
from app.modules.invoices.models import Invoice, InvoiceStatus
from app.modules.notifications import service as notifications_service
from app.modules.payments.models import (
    AllocationSource,
    Payment,
    PaymentAllocation,
    PaymentStatus,
)
from app.modules.payments.schemas import PaymentIn
from app.modules.students import service as students_service
from app.modules.students.models import StudentStatus
from app.modules.users.deps import CurrentUser

LARGE_AMOUNT_FACTOR = 10


class ConfirmationRequired(AppError):
    status_code = 422
    code = "CONFIRMATION_REQUIRED"
    message = "This amount is much larger than what is pending. Please confirm it."


@dataclass(frozen=True, slots=True)
class Recorded:
    payment: Payment
    invoice: Invoice | None
    created: bool


def get_payment(session: Session, payment_id: uuid.UUID) -> Payment:
    payment = session.scalar(select(Payment).where(Payment.id == payment_id))
    if payment is None:
        raise NotFound("Payment not found.")
    return payment


def _by_key(session: Session, key: str) -> Payment | None:
    return session.scalar(select(Payment).where(Payment.idempotency_key == key))


def _replay(session: Session, existing: Payment, student_id: uuid.UUID) -> Recorded:
    if existing.student_id != student_id:
        raise Conflict(
            "This Idempotency-Key was used for another payment.", code="IDEMPOTENCY_KEY_REUSED"
        )
    return Recorded(
        existing, invoices_service.invoice_for_payment(session, existing.id), created=False
    )


def record_payment(
    session: Session,
    user: CurrentUser,
    student_id: uuid.UUID,
    data: PaymentIn,
    idempotency_key: str,
) -> Recorded:
    existing = _by_key(session, idempotency_key)
    if existing is not None:
        return _replay(session, existing, student_id)

    student = fees_service.lock_student(session, student_id)
    if student.status is StudentStatus.PENDING:
        raise Conflict("Activate the student before recording payments.", code="STUDENT_NOT_ACTIVE")
    if data.paid_on > clock.today_ist():
        raise ValidationFailed("The payment date can't be in the future.", code="PAID_ON_FUTURE")
    # Make sure this month's due exists so FIFO sees it (lazy generation, idempotent).
    if fees_service.is_billable(student, fees_service.current_month()):
        fees_service.generate_for(session, [student], fees_service.current_month(), user.actor)

    months = sorted({clock.parse_month(m) for m in data.months}) if data.months else None
    targets = fees_service.outstanding_dues(session, student.id, months)
    if months is not None and len(targets) != len(months):
        payable = {d.month for d in targets}
        raise ValidationFailed(
            "Some selected months have nothing to pay.",
            code="MONTH_NOT_PAYABLE",
            details={"months": [m.isoformat() for m in months if m not in payable]},
        )
    pending = fees_service.pending_total(session, student.id)
    if data.amount_paise > LARGE_AMOUNT_FACTOR * pending and not data.confirm_large_amount:
        raise ConfirmationRequired(details={"pending_paise": pending})

    payment = Payment(
        school_id=current_tenant(session),
        student_id=student.id,
        amount_paise=data.amount_paise,
        mode=data.mode,
        paid_on=data.paid_on,
        reference=data.reference,
        note=data.note,
        recorded_by=user.id,
        status=PaymentStatus.ACTIVE,
        idempotency_key=idempotency_key,
        created_by=user.id,
    )
    try:
        with session.begin_nested():
            session.add(payment)
            session.flush()
    except IntegrityError:
        session.rollback()  # the same key committed concurrently: return that payment
        existing = _by_key(session, idempotency_key)
        if existing is None:
            raise
        return _replay(session, existing, student_id)

    remaining = data.amount_paise
    allocated: list[FeeDue] = []
    for due in targets:
        if remaining <= 0:
            break
        take = min(remaining, due.outstanding_paise)
        if take <= 0:
            continue
        session.add(
            PaymentAllocation(
                school_id=payment.school_id,
                payment_id=payment.id,
                fee_due_id=due.id,
                amount_paise=take,
                source=AllocationSource.DIRECT,
            )
        )
        remaining -= take
        allocated.append(due)
    session.flush()
    for due in allocated:
        fees_service.recompute_due(session, due)

    credit_after = fees_service.refresh_credit_cache(session, student.id, student.school_id)
    balance_after = fees_service.pending_total(session, student.id)
    period = (allocated[0].month, allocated[-1].month) if allocated else None
    invoice = invoices_service.issue(
        session,
        payment=payment,
        period=period,
        balance_after=balance_after,
        credit_after=credit_after,
        received_by_name=user.full_name,
    )
    audit.record(
        session,
        school_id=payment.school_id,
        actor=user.actor,
        action="CREATE",
        entity_type="payment",
        entity_id=payment.id,
        after={
            "amount_paise": payment.amount_paise,
            "mode": payment.mode.value,
            "paid_on": payment.paid_on.isoformat(),
            "months": [d.month.isoformat() for d in allocated],
            "to_credit_paise": remaining,
            "invoice_no": invoice.invoice_no,
        },
    )
    # brief §8.4.5: tell the family (inbox + push).
    notifications_service.notify(
        session,
        students_service.linked_user_ids(session, [student.id])[student.id],
        type="PAYMENT",
        title=f"Fees received {format_inr(payment.amount_paise)}",
        body=f"{student.full_name} · Invoice {invoice.invoice_no}",
        deep_link="/fees",
        payload={"payment_id": str(payment.id), "invoice_id": str(invoice.id)},
    )
    session.commit()
    return Recorded(payment, invoice, created=True)


def void_payment(session: Session, actor: Actor, payment_id: uuid.UUID, reason: str) -> Payment:
    payment = get_payment(session, payment_id)
    student = fees_service.lock_student(session, payment.student_id)
    session.refresh(payment)
    if payment.status is PaymentStatus.VOID:
        raise Conflict("This payment is already void.", code="ALREADY_VOID")
    payment.status = PaymentStatus.VOID
    payment.void_reason = reason
    payment.voided_by = actor.user_id
    payment.voided_at = clock.utcnow()
    session.flush()
    affected = list(
        session.scalars(
            select(FeeDue)
            .join(PaymentAllocation, PaymentAllocation.fee_due_id == FeeDue.id)
            .where(PaymentAllocation.payment_id == payment.id)
            .distinct()
        )
    )
    for due in affected:
        fees_service.recompute_due(session, due)
    invoice = invoices_service.invoice_for_payment(session, payment.id)
    if invoice is not None:
        invoice.status = InvoiceStatus.VOID
    session.flush()
    fees_service.apply_credit(session, actor, student.id)
    fees_service.refresh_credit_cache(session, student.id, student.school_id)
    audit.record(
        session,
        school_id=payment.school_id,
        actor=actor,
        action="VOID",
        entity_type="payment",
        entity_id=payment.id,
        before={"status": "ACTIVE"},
        after={
            "status": "VOID",
            "reason": reason,
            "reopened_months": [d.month.isoformat() for d in affected],
            "invoice_no": invoice.invoice_no if invoice else None,
        },
    )
    session.commit()
    return payment


def list_payments(session: Session, student_id: uuid.UUID) -> list[Payment]:
    return list(
        session.scalars(
            select(Payment)
            .where(Payment.student_id == student_id)
            .order_by(Payment.paid_on.desc(), Payment.created_at.desc())
        )
    )


def allocations_for(
    session: Session, payment_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[tuple[PaymentAllocation, FeeDue]]]:
    out: dict[uuid.UUID, list[tuple[PaymentAllocation, FeeDue]]] = {p: [] for p in payment_ids}
    if not payment_ids:
        return out
    rows = session.execute(
        select(PaymentAllocation, FeeDue)
        .join(FeeDue, FeeDue.id == PaymentAllocation.fee_due_id)
        .where(PaymentAllocation.payment_id.in_(payment_ids))
        .order_by(FeeDue.month)
    ).tuples()
    for alloc, due in rows:
        out[alloc.payment_id].append((alloc, due))
    return out

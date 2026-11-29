import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Header, Response, status
from sqlalchemy.orm import Session

from app.core.db import DbSession
from app.core.errors import ValidationFailed
from app.modules.invoices import service as invoices_service
from app.modules.notifications import service as notifications_service
from app.modules.payments import service
from app.modules.payments.models import Payment
from app.modules.payments.schemas import AllocationOut, InvoiceBrief, PaymentIn, PaymentOut, VoidIn
from app.modules.students import service as students_service
from app.modules.users.deps import AuthUser, HeadmasterUser

router = APIRouter(tags=["payments"])


def payments_out(session: Session, payments: list[Payment]) -> list[PaymentOut]:
    allocations = service.allocations_for(session, [p.id for p in payments])
    out: list[PaymentOut] = []
    for p in payments:
        invoice = invoices_service.invoice_for_payment(session, p.id)
        allocs = allocations.get(p.id, [])
        out.append(
            PaymentOut(
                id=p.id,
                student_id=p.student_id,
                amount_paise=p.amount_paise,
                mode=p.mode,
                paid_on=p.paid_on,
                reference=p.reference,
                note=p.note,
                status=p.status,
                recorded_by_name=students_service.creator_name(session, p.recorded_by),
                created_at=p.created_at,
                void_reason=p.void_reason,
                voided_at=p.voided_at,
                allocations=[
                    AllocationOut(month=due.month, amount_paise=a.amount_paise, source=a.source)
                    for a, due in allocs
                ],
                unallocated_paise=p.amount_paise - sum(a.amount_paise for a, _ in allocs),
                invoice=InvoiceBrief(
                    id=invoice.id,
                    invoice_no=invoice.invoice_no,
                    status=invoice.status.value,
                    pdf_ready=invoice.pdf_storage_key is not None,
                )
                if invoice
                else None,
            )
        )
    return out


@router.post("/students/{student_id}/payments", status_code=status.HTTP_201_CREATED)
def record_payment(
    student_id: uuid.UUID,
    data: PaymentIn,
    user: HeadmasterUser,
    session: DbSession,
    response: Response,
    background: BackgroundTasks,
    idempotency_key: Annotated[str | None, Header(max_length=80)] = None,
) -> PaymentOut:
    """HEADMASTER only (brief §6). A repeated Idempotency-Key returns the original payment."""
    if not idempotency_key or len(idempotency_key) < 8:
        raise ValidationFailed(
            "Send an Idempotency-Key header (a fresh random value per payment).",
            code="IDEMPOTENCY_KEY_REQUIRED",
        )
    recorded = service.record_payment(session, user, student_id, data, idempotency_key)
    if not recorded.created:
        response.status_code = status.HTTP_200_OK
    elif recorded.invoice is not None:
        background.add_task(
            invoices_service.render_in_background, recorded.invoice.school_id, recorded.invoice.id
        )
        background.add_task(notifications_service.drain_in_background, recorded.invoice.school_id)
    out = payments_out(session, [recorded.payment])[0]
    session.close()  # free the DB connection before the background render takes its own
    return out


@router.get("/students/{student_id}/payments")
def list_payments(student_id: uuid.UUID, user: AuthUser, session: DbSession) -> list[PaymentOut]:
    students_service.ensure_can_view(session, user, student_id)
    return payments_out(session, service.list_payments(session, student_id))


@router.post("/payments/{payment_id}/void")
def void_payment(
    payment_id: uuid.UUID,
    data: VoidIn,
    user: HeadmasterUser,
    session: DbSession,
    background: BackgroundTasks,
) -> PaymentOut:
    payment = service.void_payment(session, user.actor, payment_id, data.reason)
    invoice = invoices_service.invoice_for_payment(session, payment.id)
    if invoice is not None:  # re-render with the VOID watermark
        background.add_task(invoices_service.render_in_background, invoice.school_id, invoice.id)
    out = payments_out(session, [payment])[0]
    session.close()
    return out

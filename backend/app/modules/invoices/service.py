"""Invoice numbering, PDF rendering/storage and signed links (brief §8.5)."""

import base64
import logging
import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.errors import AppError, NotFound
from app.core.money import format_inr
from app.core.storage import StorageError, get_storage
from app.core.tenancy import set_tenant
from app.modules.academics import service as academics_service
from app.modules.fees.models import FeeDue, FeeDueLine
from app.modules.invoices.models import Invoice, InvoiceCounter, InvoiceStatus
from app.modules.invoices.pdf import render_pdf
from app.modules.payments.models import AllocationSource, Payment, PaymentAllocation
from app.modules.schools import service as schools_service
from app.modules.students.models import Student

logger = logging.getLogger(__name__)

_MODE_LABELS = {"CASH": "Cash", "UPI": "UPI", "ONLINE": "Online", "OTHER": "Other"}


class PdfPending(AppError):
    status_code = 409
    code = "PDF_PENDING"
    message = "The PDF is still being prepared. Try again in a moment."


def _month_label(value: date) -> str:
    return value.strftime("%B %Y")


def _date_label(value: date) -> str:
    return value.strftime("%d %b %Y")


def allocate_number(session: Session, school_id: uuid.UUID, financial_year: str) -> int:
    """Next sequence for the school + FY, under a row lock (no gaps, no duplicates)."""
    session.execute(
        pg_insert(InvoiceCounter)
        .values(id=uuid.uuid4(), school_id=school_id, financial_year=financial_year, last_number=0)
        .on_conflict_do_nothing(index_elements=["school_id", "financial_year"])
    )
    counter = session.scalar(
        select(InvoiceCounter)
        .where(InvoiceCounter.financial_year == financial_year)
        .with_for_update()
    )
    if counter is None:  # pragma: no cover - the insert above guarantees the row
        raise RuntimeError("invoice counter missing")
    counter.last_number += 1
    return counter.last_number


def issue(
    session: Session,
    *,
    payment: Payment,
    period: tuple[date, date] | None,
    balance_after: int,
    credit_after: int,
    received_by_name: str,
) -> Invoice:
    """Create the invoice row inside the payment's transaction. Caller commits."""
    settings = schools_service.get_settings(session)
    issued_at = clock.utcnow()
    fy = clock.financial_year(clock.today_ist())
    sequence = allocate_number(session, payment.school_id, fy)
    invoice = Invoice(
        school_id=payment.school_id,
        payment_id=payment.id,
        student_id=payment.student_id,
        invoice_no=f"{settings.receipt_prefix}/{fy}/{sequence:06d}",
        financial_year=fy,
        sequence=sequence,
        issued_at=issued_at,
        period_from_month=period[0] if period else None,
        period_to_month=period[1] if period else None,
        balance_after_paise=balance_after,
        credit_after_paise=credit_after,
        received_by_name=received_by_name,
        status=InvoiceStatus.ISSUED,
    )
    session.add(invoice)
    session.flush()
    return invoice


def get_invoice(session: Session, invoice_id: uuid.UUID) -> Invoice:
    invoice = session.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if invoice is None:
        raise NotFound("Invoice not found.")
    return invoice


def invoice_for_payment(session: Session, payment_id: uuid.UUID) -> Invoice | None:
    return session.scalar(select(Invoice).where(Invoice.payment_id == payment_id))


def storage_key(invoice: Invoice) -> str:
    safe = invoice.invoice_no.replace("/", "-")
    return f"schools/{invoice.school_id}/invoices/{invoice.financial_year}/{safe}.pdf"


def file_name(invoice: Invoice) -> str:
    return f"{invoice.invoice_no.replace('/', '-')}.pdf"


def _logo_data_uri(logo_path: str | None) -> str | None:
    if not logo_path:
        return None
    try:
        data = get_storage().get(get_settings().s3_bucket_invoices, logo_path)
    except StorageError:
        logger.warning("Logo unavailable for invoice rendering")
        return None
    mime = "image/png" if logo_path.lower().endswith(".png") else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def build_context(session: Session, invoice: Invoice) -> dict[str, Any]:
    settings = schools_service.get_settings(session)
    payment = session.scalar(select(Payment).where(Payment.id == invoice.payment_id))
    student = session.scalar(select(Student).where(Student.id == invoice.student_id))
    if payment is None or student is None:  # pragma: no cover - FK guarantees
        raise NotFound()
    cls = academics_service.get_class(session, student.class_id)
    rows = session.execute(
        select(PaymentAllocation, FeeDue)
        .join(FeeDue, FeeDue.id == PaymentAllocation.fee_due_id)
        .where(
            PaymentAllocation.payment_id == payment.id,
            PaymentAllocation.source == AllocationSource.DIRECT,
        )
        .order_by(FeeDue.month)
    ).tuples()
    allocations = list(rows)
    lines_by_due: dict[uuid.UUID, list[FeeDueLine]] = {}
    due_ids = [due.id for _, due in allocations]
    if due_ids:
        for line in session.scalars(
            select(FeeDueLine)
            .where(FeeDueLine.fee_due_id.in_(due_ids))
            .order_by(FeeDueLine.description)
        ):
            lines_by_due.setdefault(line.fee_due_id, []).append(line)
    months = [
        {
            "label": _month_label(due.month),
            "final": format_inr(due.final_amount_paise),
            "computed": format_inr(due.computed_amount_paise),
            "allocated": format_inr(alloc.amount_paise),
            "adjusted": due.final_amount_paise != due.computed_amount_paise
            or bool(due.override_reason),
            "reason": due.override_reason or "",
            "lines": [
                {"description": line.description, "amount": format_inr(line.amount_paise)}
                for line in lines_by_due.get(due.id, [])
            ],
        }
        for alloc, due in allocations
    ]
    allocated_total = sum(alloc.amount_paise for alloc, _ in allocations)
    start, end = invoice.period_from_month, invoice.period_to_month
    period = None
    if start and end:
        period = (
            _month_label(start) if start == end else f"{_month_label(start)} to {_month_label(end)}"
        )

    def in_period(value: date | None) -> bool:
        return bool(value and start and end and start <= clock.month_start(value) <= end)

    return {
        "school_name": settings.name,
        "school_address": settings.address,
        "school_phone": settings.phone,
        "logo_data_uri": _logo_data_uri(settings.logo_path),
        "invoice_no": invoice.invoice_no,
        "issued_on": _date_label(invoice.issued_at.astimezone(clock.IST).date()),
        "mode": _MODE_LABELS.get(payment.mode.value, payment.mode.value),
        "reference": payment.reference,
        "note": payment.note,
        "student_name": student.full_name,
        "father_name": student.father_name,
        "class_label": cls.label,
        "roll_no": student.roll_no,
        "period": period,
        "join_date": _date_label(student.join_date) if in_period(student.join_date) else None,
        "leave_date": _date_label(student.leave_date)
        if student.leave_date and in_period(student.leave_date)
        else None,
        "months": months,
        "amount": format_inr(payment.amount_paise),
        "to_credit": format_inr(payment.amount_paise - allocated_total)
        if payment.amount_paise > allocated_total
        else None,
        "balance_after": format_inr(invoice.balance_after_paise),
        "credit_after": format_inr(invoice.credit_after_paise),
        "received_by": invoice.received_by_name,
        "void": invoice.status is InvoiceStatus.VOID,
    }


def render(session: Session, invoice: Invoice) -> bytes:
    return render_pdf("invoice.html", build_context(session, invoice))


def store_pdf(session: Session, invoice: Invoice) -> bool:
    """Render + upload after the payment committed. Failure leaves the payment valid and the
    invoice 'PDF pending'; regenerate/keepalive retry later (brief §8.4.4)."""
    try:
        pdf = render(session, invoice)
        key = storage_key(invoice)
        get_storage().put(get_settings().s3_bucket_invoices, key, pdf, "application/pdf")
    except Exception:
        logger.exception("Invoice PDF failed for %s", invoice.invoice_no)
        session.rollback()
        return False
    invoice.pdf_storage_key = key
    session.commit()
    return True


def signed_link(invoice: Invoice, *, download: bool) -> str:
    if not invoice.pdf_storage_key:
        raise PdfPending()
    return get_storage().signed_url(
        get_settings().s3_bucket_invoices,
        invoice.pdf_storage_key,
        filename=file_name(invoice),
        download=download,
        content_type="application/pdf",
    )


def retry_pending(session: Session, limit: int = 20) -> int:
    pending = list(
        session.scalars(
            select(Invoice)
            .where(Invoice.pdf_storage_key.is_(None))
            .order_by(Invoice.issued_at)
            .limit(limit)
        )
    )
    return sum(1 for invoice in pending if store_pdf(session, invoice))


def render_in_background(school_id: uuid.UUID, invoice_id: uuid.UUID) -> None:
    """BackgroundTasks target: render after the response is sent, in a fresh session, so
    recording a payment stays fast even on a cold free-tier instance."""
    session = get_sessionmaker()()
    try:
        set_tenant(session, school_id)
        invoice = session.scalar(select(Invoice).where(Invoice.id == invoice_id))
        if invoice is not None:
            store_pdf(session, invoice)
    finally:
        session.close()

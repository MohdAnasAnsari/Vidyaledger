import uuid
from datetime import date, datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.db import DbSession
from app.core.storage import SIGNED_URL_SECONDS
from app.modules.invoices import service
from app.modules.invoices.models import Invoice
from app.modules.students import service as students_service
from app.modules.users.deps import AuthUser, HeadmasterUser

router = APIRouter(prefix="/invoices", tags=["invoices"])


class InvoiceOut(BaseModel):
    id: uuid.UUID
    invoice_no: str
    payment_id: uuid.UUID
    student_id: uuid.UUID
    issued_at: datetime
    period_from_month: date | None
    period_to_month: date | None
    status: str
    pdf_ready: bool


class LinkOut(BaseModel):
    url: str
    expires_in: int
    file_name: str


def _out(invoice: Invoice) -> InvoiceOut:
    return InvoiceOut(
        id=invoice.id,
        invoice_no=invoice.invoice_no,
        payment_id=invoice.payment_id,
        student_id=invoice.student_id,
        issued_at=invoice.issued_at,
        period_from_month=invoice.period_from_month,
        period_to_month=invoice.period_to_month,
        status=invoice.status.value,
        pdf_ready=invoice.pdf_storage_key is not None,
    )


def _visible(session: DbSession, user: AuthUser, invoice_id: uuid.UUID) -> Invoice:
    invoice = service.get_invoice(session, invoice_id)
    students_service.ensure_can_view(session, user, invoice.student_id)  # 404 if not linked
    return invoice


@router.get("/{invoice_id}")
def get_invoice(invoice_id: uuid.UUID, user: AuthUser, session: DbSession) -> InvoiceOut:
    return _out(_visible(session, user, invoice_id))


@router.get("/{invoice_id}/link")
def invoice_link(
    invoice_id: uuid.UUID, user: AuthUser, session: DbSession, download: bool = False
) -> LinkOut:
    """A presigned URL valid for 5 minutes (brief §8.5): inline view or download."""
    invoice = _visible(session, user, invoice_id)
    return LinkOut(
        url=service.signed_link(invoice, download=download),
        expires_in=SIGNED_URL_SECONDS,
        file_name=service.file_name(invoice),
    )


@router.post("/{invoice_id}/regenerate")
def regenerate(invoice_id: uuid.UUID, _: HeadmasterUser, session: DbSession) -> InvoiceOut:
    invoice = service.get_invoice(session, invoice_id)
    service.store_pdf(session, invoice)
    return _out(service.get_invoice(session, invoice_id))

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import TenantScoped, Timestamped, UUIDPrimaryKey, str_enum


class InvoiceCounter(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    """Row-locked (SELECT … FOR UPDATE) while issuing, so numbers are sequential with no
    gaps on success: a failed payment rolls the increment back with it."""

    __tablename__ = "invoice_counters"

    financial_year: Mapped[str] = mapped_column(String(7))
    last_number: Mapped[int] = mapped_column(default=0)

    __table_args__ = (UniqueConstraint("school_id", "financial_year"),)


class InvoiceStatus(enum.StrEnum):
    ISSUED = "ISSUED"
    VOID = "VOID"


class Invoice(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    __tablename__ = "invoices"

    payment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), unique=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    invoice_no: Mapped[str] = mapped_column(String(40))
    financial_year: Mapped[str] = mapped_column(String(7))
    sequence: Mapped[int] = mapped_column()
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_from_month: Mapped[date | None] = mapped_column(Date, default=None)
    period_to_month: Mapped[date | None] = mapped_column(Date, default=None)
    # Snapshot at issue time, so a regenerated PDF prints the same figures.
    balance_after_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    credit_after_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    received_by_name: Mapped[str] = mapped_column(String(120))
    # NULL until the PDF is rendered and stored ("PDF pending", brief §8.4.4).
    pdf_storage_key: Mapped[str | None] = mapped_column(String(300), default=None)
    status: Mapped[InvoiceStatus] = mapped_column(
        str_enum(InvoiceStatus, "invoice_status"), default=InvoiceStatus.ISSUED
    )

    __table_args__ = (UniqueConstraint("school_id", "invoice_no"),)

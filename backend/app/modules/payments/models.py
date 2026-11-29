import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import Actors, TenantScoped, Timestamped, UUIDPrimaryKey, str_enum


class PaymentMode(enum.StrEnum):
    CASH = "CASH"
    UPI = "UPI"
    ONLINE = "ONLINE"  # future gateway (brief §4 extension point)
    OTHER = "OTHER"


class PaymentStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    VOID = "VOID"


class Payment(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    """Money received. Never deleted: voided with a reason (brief §0.8)."""

    __tablename__ = "payments"

    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    mode: Mapped[PaymentMode] = mapped_column(str_enum(PaymentMode, "payment_mode"))
    paid_on: Mapped[date] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(80), default=None)
    note: Mapped[str | None] = mapped_column(String(300), default=None)
    recorded_by: Mapped[uuid.UUID] = mapped_column()
    status: Mapped[PaymentStatus] = mapped_column(
        str_enum(PaymentStatus, "payment_status"), default=PaymentStatus.ACTIVE
    )
    void_reason: Mapped[str | None] = mapped_column(String(300), default=None)
    voided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Client-generated key: a retried/double-tapped submit returns the original payment.
    idempotency_key: Mapped[str] = mapped_column(String(80))

    __table_args__ = (
        UniqueConstraint("school_id", "idempotency_key"),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        Index("ix_payments_school_paid_on", "school_id", "paid_on"),
    )


class AllocationSource(enum.StrEnum):
    DIRECT = "DIRECT"  # allocated when the payment was recorded
    CREDIT = "CREDIT"  # the payment's leftover (credit) applied to a later due


class PaymentAllocation(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    """How much of a payment went to which month's due."""

    __tablename__ = "payment_allocations"

    payment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), index=True
    )
    fee_due_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fee_dues.id", ondelete="RESTRICT"), index=True
    )
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    source: Mapped[AllocationSource] = mapped_column(
        str_enum(AllocationSource, "allocation_source")
    )

    __table_args__ = (CheckConstraint("amount_paise > 0", name="amount_positive"),)

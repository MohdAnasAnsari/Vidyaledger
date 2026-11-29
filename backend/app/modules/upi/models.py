import enum
import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import Actors, TenantScoped, Timestamped, UUIDPrimaryKey, str_enum


class ClaimStatus(enum.StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class PaymentClaim(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    __tablename__ = "payment_claims"

    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    claimed_by: Mapped[uuid.UUID] = mapped_column()
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    # UPI transaction reference (UTR), stored upper-case without spaces.
    reference: Mapped[str] = mapped_column(String(40))
    paid_on: Mapped[date] = mapped_column(Date)
    # Months the family meant to pay (YYYY-MM). Empty = oldest pending first.
    months: Mapped[list[str]] = mapped_column(JSONB, default=list)
    note: Mapped[str | None] = mapped_column(String(300), default=None)
    status: Mapped[ClaimStatus] = mapped_column(
        str_enum(ClaimStatus, "payment_claim_status"), default=ClaimStatus.PENDING
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    reject_reason: Mapped[str | None] = mapped_column(String(300), default=None)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), default=None, index=True
    )

    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        # One live claim per UTR: a rejected one may be claimed again.
        Index(
            "uq_payment_claims_live_reference",
            "school_id",
            "reference",
            unique=True,
            postgresql_where=text("status <> 'REJECTED'"),
        ),
        Index("ix_payment_claims_school_status", "school_id", "status"),
    )

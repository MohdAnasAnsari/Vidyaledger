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


class FeeScope(enum.StrEnum):
    CLASS = "CLASS"  # charged to every student of the class
    SUBJECT = "SUBJECT"  # charged only to students taking the subject


class FeeItem(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    """An amount per month. Changing an amount closes this row and inserts a new one;
    amounts are never updated in place (brief §5)."""

    __tablename__ = "fee_items"

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_sessions.id", ondelete="RESTRICT"), index=True
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("classes.id", ondelete="RESTRICT"), index=True
    )
    scope: Mapped[FeeScope] = mapped_column(str_enum(FeeScope, "fee_scope"))
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), index=True, default=None
    )
    name: Mapped[str] = mapped_column(String(80))
    monthly_amount_paise: Mapped[int] = mapped_column(BigInteger)
    effective_from_month: Mapped[date] = mapped_column(Date)
    effective_to_month: Mapped[date | None] = mapped_column(Date, default=None)
    is_active: Mapped[bool] = mapped_column(default=True)

    __table_args__ = (
        CheckConstraint("monthly_amount_paise >= 0", name="amount_non_negative"),
        CheckConstraint(
            "(scope = 'CLASS' AND subject_id IS NULL) "
            "OR (scope = 'SUBJECT' AND subject_id IS NOT NULL)",
            name="scope_subject",
        ),
        CheckConstraint("extract(day from effective_from_month) = 1", name="from_first_day"),
        CheckConstraint(
            "effective_to_month IS NULL OR (extract(day from effective_to_month) = 1 "
            "AND effective_to_month >= effective_from_month)",
            name="to_valid",
        ),
        Index("ix_fee_items_school_class", "school_id", "class_id"),
    )


class DueStatus(enum.StrEnum):
    DUE = "DUE"
    PARTIAL = "PARTIAL"
    PAID = "PAID"
    WAIVED = "WAIVED"  # HM set the month to ₹0
    VOID = "VOID"


class FeeDue(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    """What one student owes for one month. Generated once; never recomputed automatically
    (brief §8.2). The HM may override `final_amount_paise` with a reason."""

    __tablename__ = "fee_dues"

    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    month: Mapped[date] = mapped_column(Date)
    computed_amount_paise: Mapped[int] = mapped_column(BigInteger)
    final_amount_paise: Mapped[int] = mapped_column(BigInteger)
    override_reason: Mapped[str | None] = mapped_column(String(300), default=None)
    overridden_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    overridden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    paid_amount_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[DueStatus] = mapped_column(str_enum(DueStatus, "due_status"))

    __table_args__ = (
        UniqueConstraint("student_id", "month"),
        Index("ix_fee_dues_school_month_status", "school_id", "month", "status"),
        CheckConstraint(
            "computed_amount_paise >= 0 AND final_amount_paise >= 0 AND paid_amount_paise >= 0",
            name="amounts_non_negative",
        ),
        CheckConstraint("extract(day from month) = 1", name="month_first_day"),
    )

    @property
    def outstanding_paise(self) -> int:
        if self.status in (DueStatus.WAIVED, DueStatus.VOID):
            return 0
        return max(self.final_amount_paise - self.paid_amount_paise, 0)


class FeeDueLine(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    """Snapshot of how computed_amount was built (printed on the invoice)."""

    __tablename__ = "fee_due_lines"

    fee_due_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fee_dues.id", ondelete="CASCADE"), index=True
    )
    fee_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fee_items.id", ondelete="RESTRICT"), index=True
    )
    description: Mapped[str] = mapped_column(String(120))
    amount_paise: Mapped[int] = mapped_column(BigInteger)


class StudentCredit(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    """Cache of a student's unapplied payment money (advance / overpayment). The source of
    truth is Σ active payments - Σ their allocations (D-061)."""

    __tablename__ = "student_credit"

    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.id", ondelete="RESTRICT"), unique=True
    )
    balance_paise: Mapped[int] = mapped_column(BigInteger, default=0)

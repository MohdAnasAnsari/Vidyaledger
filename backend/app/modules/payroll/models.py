import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import Actors, TenantScoped, Timestamped, UUIDPrimaryKey, str_enum
from app.modules.payments.models import PaymentMode, PaymentStatus


class TeacherPayment(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    """Money paid to a teacher for a month. Several per month are fine (advance + balance).
    Never deleted: voided with a reason."""

    __tablename__ = "teacher_payments"

    teacher_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    for_month: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    paid_on: Mapped[date] = mapped_column(Date)
    mode: Mapped[PaymentMode] = mapped_column(str_enum(PaymentMode, "teacher_payment_mode"))
    note: Mapped[str | None] = mapped_column(String(300), default=None)
    recorded_by: Mapped[uuid.UUID] = mapped_column()
    status: Mapped[PaymentStatus] = mapped_column(
        str_enum(PaymentStatus, "teacher_payment_status"), default=PaymentStatus.ACTIVE
    )
    void_reason: Mapped[str | None] = mapped_column(String(300), default=None)
    voided_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        CheckConstraint("extract(day from for_month) = 1", name="for_month_first_day"),
        Index("ix_teacher_payments_school_month", "school_id", "for_month"),
    )

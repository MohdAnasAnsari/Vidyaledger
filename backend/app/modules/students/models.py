import enum
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import Actors, SoftDelete, TenantScoped, Timestamped, UUIDPrimaryKey, str_enum


class StudentStatus(enum.StrEnum):
    PENDING = "PENDING"  # draft added in-app, not yet activated (no login, no dues)
    ACTIVE = "ACTIVE"
    LEFT = "LEFT"


class StudentSource(enum.StrEnum):
    GOOGLE_FORM = "GOOGLE_FORM"
    APP = "APP"


class Student(UUIDPrimaryKey, Timestamped, Actors, SoftDelete, TenantScoped, Base):
    __tablename__ = "students"

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_sessions.id", ondelete="RESTRICT"), index=True
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("classes.id", ondelete="RESTRICT"), index=True
    )
    roll_no: Mapped[int | None] = mapped_column(default=None)
    full_name: Mapped[str] = mapped_column(String(120))
    father_name: Mapped[str] = mapped_column(String(120))
    student_phone: Mapped[str | None] = mapped_column(String(10), default=None)
    # The family's login phone: siblings share it (brief §5, D-049).
    father_phone: Mapped[str] = mapped_column(String(10))
    address: Mapped[str | None] = mapped_column(String(400), default=None)
    dob: Mapped[date | None] = mapped_column(Date, default=None)
    join_date: Mapped[date] = mapped_column(Date)
    leave_date: Mapped[date | None] = mapped_column(Date, default=None)
    status: Mapped[StudentStatus] = mapped_column(
        str_enum(StudentStatus, "student_status"), default=StudentStatus.ACTIVE
    )
    source: Mapped[StudentSource] = mapped_column(str_enum(StudentSource, "student_source"))
    consent_given_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    __table_args__ = (
        Index(
            "uq_students_roll_no",
            "school_id",
            "session_id",
            "class_id",
            "roll_no",
            unique=True,
            postgresql_where=text("roll_no IS NOT NULL AND deleted_at IS NULL"),
        ),
        Index("ix_students_school_class_status", "school_id", "class_id", "status"),
        Index("ix_students_school_father_phone", "school_id", "father_phone"),
        CheckConstraint("leave_date IS NULL OR leave_date >= join_date", name="leave_after_join"),
    )


class StudentSubject(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    """A subject the student takes from `from_month` to `to_month` (inclusive; NULL = open).
    Months are stored as the first day of the month."""

    __tablename__ = "student_subjects"

    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), index=True
    )
    from_month: Mapped[date] = mapped_column(Date)
    to_month: Mapped[date | None] = mapped_column(Date, default=None)

    __table_args__ = (
        CheckConstraint("extract(day from from_month) = 1", name="from_month_first_day"),
        CheckConstraint(
            "to_month IS NULL OR (extract(day from to_month) = 1 AND to_month >= from_month)",
            name="to_month_valid",
        ),
    )


class StudentUserLink(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    """Links a student login (one per phone) to each child it may see."""

    __tablename__ = "student_user_links"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True
    )

    __table_args__ = (UniqueConstraint("user_id", "student_id"),)


class IntakeStatus(enum.StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    DUPLICATE = "DUPLICATE"  # possible duplicate; still reviewable


class IntakeSubmission(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    __tablename__ = "intake_submissions"

    external_id: Mapped[str] = mapped_column(String(128))
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    normalized: Mapped[dict[str, Any]] = mapped_column(JSONB)
    validation_errors: Mapped[list[dict[str, str]]] = mapped_column(JSONB, default=list)
    duplicate_student_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    status: Mapped[IntakeStatus] = mapped_column(
        str_enum(IntakeStatus, "intake_status"), default=IntakeStatus.PENDING
    )
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consent_given_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    reject_reason: Mapped[str | None] = mapped_column(String(300), default=None)
    student_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("students.id", ondelete="SET NULL"), index=True, default=None
    )

    __table_args__ = (
        UniqueConstraint("school_id", "external_id"),
        Index("ix_intake_school_status_created", "school_id", "status", "created_at"),
    )

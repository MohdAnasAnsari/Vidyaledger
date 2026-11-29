import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import Actors, TenantScoped, Timestamped, UUIDPrimaryKey, str_enum


class AttendanceStatus(enum.StrEnum):
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    LEAVE = "LEAVE"
    HALF_DAY = "HALF_DAY"  # counts as 0.5 in reports


class TeacherSource(enum.StrEnum):
    SELF = "SELF"
    HEADMASTER = "HEADMASTER"


class Holiday(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    __tablename__ = "holidays"

    date: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(120))

    __table_args__ = (UniqueConstraint("school_id", "date"),)


class StudentAttendance(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    __tablename__ = "student_attendance"

    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("classes.id", ondelete="RESTRICT"), index=True
    )
    date: Mapped[date] = mapped_column(Date)
    status: Mapped[AttendanceStatus] = mapped_column(
        str_enum(AttendanceStatus, "attendance_status")
    )
    marked_by: Mapped[uuid.UUID] = mapped_column()
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    edited_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    __table_args__ = (
        UniqueConstraint("student_id", "date"),
        Index("ix_student_attendance_class_date", "school_id", "class_id", "date"),
    )


class TeacherAttendance(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    __tablename__ = "teacher_attendance"

    teacher_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    date: Mapped[date] = mapped_column(Date)
    status: Mapped[AttendanceStatus] = mapped_column(
        str_enum(AttendanceStatus, "teacher_attendance_status")
    )
    check_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    source: Mapped[TeacherSource] = mapped_column(
        str_enum(TeacherSource, "teacher_attendance_source")
    )
    marked_by: Mapped[uuid.UUID] = mapped_column()
    edited_by: Mapped[uuid.UUID | None] = mapped_column(default=None)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    note: Mapped[str | None] = mapped_column(String(300), default=None)

    __table_args__ = (
        UniqueConstraint("teacher_user_id", "date"),
        Index("ix_teacher_attendance_school_date", "school_id", "date"),
    )

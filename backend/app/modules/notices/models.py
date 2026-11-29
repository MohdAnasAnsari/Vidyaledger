import enum
import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import Actors, SoftDelete, TenantScoped, Timestamped, UUIDPrimaryKey, str_enum


class NoticeType(enum.StrEnum):
    ASSIGNMENT = "ASSIGNMENT"
    NOTICE = "NOTICE"
    STUDY_MATERIAL = "STUDY_MATERIAL"


class Audience(enum.StrEnum):
    CLASS = "CLASS"
    STUDENTS = "STUDENTS"
    ALL_SCHOOL = "ALL_SCHOOL"


class Notice(UUIDPrimaryKey, Timestamped, Actors, SoftDelete, TenantScoped, Base):
    __tablename__ = "notices"

    author_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    type: Mapped[NoticeType] = mapped_column(str_enum(NoticeType, "notice_type"))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    link_url: Mapped[str | None] = mapped_column(String(500), default=None)
    file_storage_key: Mapped[str | None] = mapped_column(String(400), default=None)
    file_name: Mapped[str | None] = mapped_column(String(200), default=None)
    file_mime: Mapped[str | None] = mapped_column(String(120), default=None)
    file_size: Mapped[int | None] = mapped_column(BigInteger, default=None)
    audience: Mapped[Audience] = mapped_column(str_enum(Audience, "notice_audience"))
    due_date: Mapped[date | None] = mapped_column(Date, default=None)

    __table_args__ = (Index("ix_notices_school_created", "school_id", "created_at"),)


class NoticeTarget(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    """What the author chose (a class or a student); recipients are materialised from it."""

    __tablename__ = "notice_targets"

    notice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notices.id", ondelete="CASCADE"), index=True
    )
    class_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("classes.id", ondelete="CASCADE"), index=True, default=None
    )
    student_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True, default=None
    )


class NoticeRecipient(UUIDPrimaryKey, Timestamped, TenantScoped, Base):
    """Students who were ACTIVE in the audience at send time (late joiners don't see it,
    D-029). read_at tracks the student's first open."""

    __tablename__ = "notice_recipients"

    notice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notices.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), index=True
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    __table_args__ = (UniqueConstraint("notice_id", "student_id"),)

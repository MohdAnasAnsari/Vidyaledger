import uuid

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import Actors, SoftDelete, TenantScoped, Timestamped, UUIDPrimaryKey


class SchoolClass(UUIDPrimaryKey, Timestamped, Actors, SoftDelete, TenantScoped, Base):
    """A class in one academic session, e.g. "6" section "A" (brief §5)."""

    __tablename__ = "classes"

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_sessions.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(20))
    section: Mapped[str | None] = mapped_column(String(10), default=None)
    display_order: Mapped[int] = mapped_column(default=0)

    __table_args__ = (
        UniqueConstraint(
            "school_id", "session_id", "name", "section", postgresql_nulls_not_distinct=True
        ),
    )

    @property
    def label(self) -> str:
        return f"{self.name}-{self.section}" if self.section else self.name


class Subject(UUIDPrimaryKey, Timestamped, Actors, SoftDelete, TenantScoped, Base):
    __tablename__ = "subjects"

    name: Mapped[str] = mapped_column(String(60))
    code: Mapped[str] = mapped_column(String(20))

    __table_args__ = (UniqueConstraint("school_id", "code"),)


class ClassSubject(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    """Subjects offered in a class."""

    __tablename__ = "class_subjects"

    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("classes.id", ondelete="CASCADE"), index=True
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), index=True
    )

    __table_args__ = (UniqueConstraint("class_id", "subject_id"),)


class TeacherClassAssignment(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    """A teacher teaches a class (optionally one subject); `is_class_teacher` marks the class
    teacher."""

    __tablename__ = "teacher_class_assignments"

    teacher_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("classes.id", ondelete="CASCADE"), index=True
    )
    subject_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), index=True, default=None
    )
    is_class_teacher: Mapped[bool] = mapped_column(default=False)

    __table_args__ = (
        UniqueConstraint(
            "teacher_user_id", "class_id", "subject_id", postgresql_nulls_not_distinct=True
        ),
        Index("ix_teacher_class_assignments_school_teacher", "school_id", "teacher_user_id"),
    )

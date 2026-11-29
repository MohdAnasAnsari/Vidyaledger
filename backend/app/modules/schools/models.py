import enum
from datetime import date
from typing import Any

from sqlalchemy import CheckConstraint, Date, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import Actors, TenantScoped, Timestamped, UUIDPrimaryKey, str_enum


class SchoolStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class School(UUIDPrimaryKey, Timestamped, Base):
    """The tenant itself (not tenant-scoped)."""

    __tablename__ = "schools"

    name: Mapped[str] = mapped_column(String(160))
    code: Mapped[str] = mapped_column(String(32), unique=True)
    status: Mapped[SchoolStatus] = mapped_column(
        str_enum(SchoolStatus, "school_status"), default=SchoolStatus.ACTIVE
    )
    # HMAC key the Google Apps Script uses to sign intake webhooks (brief §8.1).
    intake_secret: Mapped[str] = mapped_column(String(128))


class SchoolSettingsRow(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    __tablename__ = "school_settings"

    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    __table_args__ = (UniqueConstraint("school_id"),)


class FeatureFlag(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    __tablename__ = "feature_flags"

    key: Mapped[str] = mapped_column(String(40))
    enabled: Mapped[bool]

    __table_args__ = (UniqueConstraint("school_id", "key"),)


class AcademicSession(UUIDPrimaryKey, Timestamped, Actors, TenantScoped, Base):
    __tablename__ = "academic_sessions"

    name: Mapped[str] = mapped_column(String(20))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    is_current: Mapped[bool] = mapped_column(default=False)

    __table_args__ = (
        UniqueConstraint("school_id", "name"),
        CheckConstraint("end_date > start_date", name="dates_ordered"),
        # Exactly one current session per school.
        Index(
            "uq_academic_sessions_one_current",
            "school_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

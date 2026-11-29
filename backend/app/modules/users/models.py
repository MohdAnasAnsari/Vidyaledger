import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import Actors, SoftDelete, TenantScoped, Timestamped, UUIDPrimaryKey, str_enum


class Role(enum.StrEnum):
    STUDENT = "STUDENT"
    TEACHER = "TEACHER"
    HEADMASTER = "HEADMASTER"


class User(UUIDPrimaryKey, Timestamped, Actors, SoftDelete, TenantScoped, Base):
    """One login. A STUDENT user is a *student login* per phone and can be linked to several
    students (siblings) via student_user_links (brief §5)."""

    __tablename__ = "users"

    role: Mapped[Role] = mapped_column(str_enum(Role, "user_role"))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(10))
    password_hash: Mapped[str | None] = mapped_column(String(255), default=None)
    pin_hash: Mapped[str | None] = mapped_column(String(255), default=None)
    must_change_secret: Mapped[bool] = mapped_column(default=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    failed_attempts: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    __table_args__ = (
        UniqueConstraint("school_id", "phone", "role"),
        Index("ix_users_phone", "phone"),
    )

    @property
    def secret_hash(self) -> str | None:
        return self.pin_hash if self.role is Role.STUDENT else self.password_hash


class RefreshToken(UUIDPrimaryKey, Base):
    """Rotating refresh token. All tokens issued from one login share a family_id so a
    reused (already rotated) token can revoke the whole family (brief §7)."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    user_agent: Mapped[str | None] = mapped_column(String(300), default=None)
    ip: Mapped[str | None] = mapped_column(String(64), default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

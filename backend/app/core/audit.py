"""Append-only audit log (brief §0.9): every create/update/delete/void writes one row in
the same transaction as the change. A DB trigger blocks UPDATE/DELETE on the table."""

import enum
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.context import get_request_context
from app.core.db import Base
from app.core.models import TenantScoped, UUIDPrimaryKey


class AuditLog(UUIDPrimaryKey, TenantScoped, Base):
    __tablename__ = "audit_logs"

    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    actor_role: Mapped[str] = mapped_column(String(24))
    action: Mapped[str] = mapped_column(String(40))
    entity_type: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_audit_logs_school_created", "school_id", "created_at"),
        Index("ix_audit_logs_entity", "school_id", "entity_type", "entity_id"),
    )


@dataclass(frozen=True, slots=True)
class Actor:
    """Who performed an action. user_id None = system (cron job, script)."""

    user_id: uuid.UUID | None
    role: str

    @classmethod
    def system(cls) -> "Actor":
        return cls(user_id=None, role="SYSTEM")


def _json_safe(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [_json_safe(v) for v in value]
    return value


def snapshot(obj: object, *fields: str) -> dict[str, Any]:
    """JSON-safe dict of the named attributes. Never pass secret fields (hashes)."""
    return {name: _json_safe(getattr(obj, name)) for name in fields}


def record(
    session: Session,
    *,
    school_id: uuid.UUID,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | str | None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> AuditLog:
    ctx = get_request_context()
    entry = AuditLog(
        school_id=school_id,
        actor_user_id=actor.user_id,
        actor_role=actor.role,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        before=_json_safe(before) if before is not None else None,
        after=_json_safe(after) if after is not None else None,
        ip=ctx.ip,
        user_agent=ctx.user_agent,
    )
    session.add(entry)
    return entry


def changed_fields(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Only the keys whose values differ, as {'before': {...}, 'after': {...}}."""
    keys = [k for k in after if before.get(k) != after.get(k)]
    return {"before": {k: before.get(k) for k in keys}, "after": {k: after[k] for k in keys}}

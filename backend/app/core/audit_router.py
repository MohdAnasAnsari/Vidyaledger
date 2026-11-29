"""Audit log viewer (HM only). Read-only: there are no update/delete endpoints by design."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.core.audit import AuditLog
from app.core.db import DbSession
from app.core.pagination import Page, Paging, paginate
from app.modules.users.deps import HeadmasterUser

router = APIRouter(prefix="/audit-logs", tags=["audit"])


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_role: str
    action: str
    entity_type: str
    entity_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    created_at: datetime


@router.get("")
def list_audit_logs(
    _: HeadmasterUser,
    session: DbSession,
    paging: Paging,
    entity_type: Annotated[str | None, Query(max_length=60)] = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    actor_user_id: uuid.UUID | None = None,
    action: Annotated[str | None, Query(max_length=40)] = None,
) -> Page[AuditLogOut]:
    stmt = select(AuditLog)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if actor_user_id:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    rows, total = paginate(session, stmt.order_by(AuditLog.created_at.desc()), paging)
    return Page(
        items=[AuditLogOut.model_validate(r) for r in rows],
        page=paging.page,
        limit=paging.limit,
        total=total,
    )

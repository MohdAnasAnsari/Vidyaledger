import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.core.db import DbSession
from app.core.pagination import Paging
from app.modules.notifications import service
from app.modules.users.deps import AuthUser

router = APIRouter(tags=["notifications"])


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: str
    title: str
    body: str
    deep_link: str | None
    payload: dict[str, Any]
    read_at: datetime | None
    created_at: datetime


class InboxOut(BaseModel):
    items: list[NotificationOut]
    page: int
    limit: int
    total: int
    unread: int


class PushKeys(BaseModel):
    p256dh: Annotated[str, Field(min_length=10, max_length=200)]
    auth: Annotated[str, Field(min_length=8, max_length=100)]


class SubscribeIn(BaseModel):
    model_config = ConfigDict(extra="ignore")  # browsers add expirationTime etc.

    endpoint: Annotated[str, Field(pattern=r"^https://", max_length=1000)]
    keys: PushKeys


class UnsubscribeIn(BaseModel):
    endpoint: Annotated[str, Field(max_length=1000)]


class PushConfigOut(BaseModel):
    enabled: bool
    public_key: str | None


@router.get("/notifications")
def inbox(
    user: AuthUser, session: DbSession, paging: Paging, unread_only: bool = False
) -> InboxOut:
    rows, total, unread = service.list_inbox(session, user.id, paging, unread_only=unread_only)
    return InboxOut(
        items=[NotificationOut.model_validate(r) for r in rows],
        page=paging.page,
        limit=paging.limit,
        total=total,
        unread=unread,
    )


@router.post("/notifications/{notification_id}/read")
def read_one(notification_id: uuid.UUID, user: AuthUser, session: DbSession) -> NotificationOut:
    return NotificationOut.model_validate(service.mark_read(session, user.id, notification_id))


@router.post("/notifications/read-all")
def read_all(user: AuthUser, session: DbSession) -> dict[str, int]:
    return {"updated": service.mark_all_read(session, user.id)}


@router.get("/push/config")
def push_config(_: AuthUser) -> PushConfigOut:
    settings = get_settings()
    enabled = bool(settings.vapid_public_key and settings.vapid_private_key)
    return PushConfigOut(enabled=enabled, public_key=settings.vapid_public_key or None)


@router.post("/push/subscribe", status_code=status.HTTP_204_NO_CONTENT)
def push_subscribe(data: SubscribeIn, request: Request, user: AuthUser, session: DbSession) -> None:
    service.subscribe(
        session,
        user.id,
        endpoint=data.endpoint,
        p256dh=data.keys.p256dh,
        auth=data.keys.auth,
        user_agent=(request.headers.get("user-agent") or "")[:300] or None,
    )


@router.delete("/push/subscribe", status_code=status.HTTP_204_NO_CONTENT)
def push_unsubscribe(data: UnsubscribeIn, user: AuthUser, session: DbSession) -> None:
    service.unsubscribe(session, user.id, data.endpoint)

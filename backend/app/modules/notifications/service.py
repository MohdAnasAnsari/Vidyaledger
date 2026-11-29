"""Inbox + push outbox (brief §8.11)."""

import logging
import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core import clock
from app.core.db import get_sessionmaker
from app.core.errors import NotFound
from app.core.pagination import PageParams
from app.core.tenancy import current_tenant, set_tenant, system_scope
from app.modules.notifications import channels
from app.modules.notifications.models import (
    Notification,
    NotificationOutbox,
    OutboxStatus,
    PushSubscription,
)

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
DRAIN_BATCH = 50


# ------------------------------------------------------------------ creating


def notify(
    session: Session,
    user_ids: Iterable[uuid.UUID],
    *,
    type: str,
    title: str,
    body: str,
    deep_link: str | None = None,
    payload: dict[str, Any] | None = None,
) -> list[Notification]:
    """Create inbox items (one per distinct user) and queue their push copies. Caller
    commits, then schedules `drain_in_background`."""
    school_id = current_tenant(session)
    created: list[Notification] = []
    for user_id in dict.fromkeys(user_ids):
        item = Notification(
            school_id=school_id,
            user_id=user_id,
            type=type,
            title=title[:160],
            body=body[:500],
            deep_link=deep_link,
            payload=payload or {},
        )
        session.add(item)
        created.append(item)
    session.flush()
    for item in created:
        session.add(NotificationOutbox(school_id=school_id, notification_id=item.id))
    return created


# ------------------------------------------------------------------ inbox


def list_inbox(
    session: Session, user_id: uuid.UUID, params: PageParams, *, unread_only: bool
) -> tuple[list[Notification], int, int]:
    stmt = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    unread = unread_count(session, user_id)
    rows = list(
        session.scalars(
            stmt.order_by(Notification.created_at.desc()).limit(params.limit).offset(params.offset)
        )
    )
    return rows, total, unread


def unread_count(session: Session, user_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        )
        or 0
    )


def mark_read(session: Session, user_id: uuid.UUID, notification_id: uuid.UUID) -> Notification:
    item = session.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user_id
        )
    )
    if item is None:
        raise NotFound("Notification not found.")
    if item.read_at is None:
        item.read_at = clock.utcnow()
        session.commit()
    return item


def mark_all_read(session: Session, user_id: uuid.UUID) -> int:
    result = session.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        .values(read_at=clock.utcnow())
    )
    session.commit()
    return int(getattr(result, "rowcount", 0) or 0)


# ------------------------------------------------------------------ push subscriptions


def subscribe(
    session: Session,
    user_id: uuid.UUID,
    *,
    endpoint: str,
    p256dh: str,
    auth: str,
    user_agent: str | None,
) -> PushSubscription:
    """Upsert by endpoint. A browser that changes hands (shared phone) moves to the new user;
    one registered in another school is replaced."""
    school_id = current_tenant(session)
    with system_scope(session):
        existing = session.scalar(
            select(PushSubscription).where(PushSubscription.endpoint == endpoint)
        )
        if existing is not None and existing.school_id != school_id:
            session.delete(existing)
            session.flush()
            existing = None
    if existing is None:
        existing = PushSubscription(
            school_id=school_id, user_id=user_id, endpoint=endpoint, p256dh=p256dh, auth=auth
        )
        session.add(existing)
    existing.user_id = user_id
    existing.p256dh = p256dh
    existing.auth = auth
    existing.user_agent = user_agent
    existing.failed_count = 0
    session.commit()
    return existing


def unsubscribe(session: Session, user_id: uuid.UUID, endpoint: str) -> None:
    session.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user_id, PushSubscription.endpoint == endpoint
        )
    )
    session.commit()


# ------------------------------------------------------------------ delivery


def drain(session: Session, limit: int = DRAIN_BATCH) -> int:
    """Send pending pushes for the session's school. Returns how many outbox rows finished."""
    rows = list(
        session.execute(
            select(NotificationOutbox, Notification)
            .join(Notification, Notification.id == NotificationOutbox.notification_id)
            .where(NotificationOutbox.status == OutboxStatus.PENDING)
            .order_by(NotificationOutbox.created_at)
            .limit(limit)
            .with_for_update(of=NotificationOutbox, skip_locked=True)
        ).tuples()
    )
    if not rows:
        return 0
    channel = channels.get_channel()
    finished = 0
    subs_by_user: dict[uuid.UUID, list[PushSubscription]] = {}
    user_ids = {n.user_id for _, n in rows}
    for sub in session.scalars(
        select(PushSubscription).where(PushSubscription.user_id.in_(user_ids))
    ):
        subs_by_user.setdefault(sub.user_id, []).append(sub)

    for outbox, note in rows:
        outbox.attempts += 1
        payload = {
            "title": note.title,
            "body": note.body,
            "url": note.deep_link or "/notifications",
            "id": str(note.id),
        }
        retry = False
        errors: list[str] = []
        for sub in subs_by_user.get(note.user_id, []):
            outcome, error = channel.send(
                channels.Target(sub.endpoint, sub.p256dh, sub.auth), payload
            )
            if outcome is channels.Outcome.SENT:
                sub.last_success_at = clock.utcnow()
                sub.failed_count = 0
            elif outcome is channels.Outcome.GONE:
                session.delete(sub)  # expired subscription (NOT-07)
                subs_by_user[note.user_id] = [s for s in subs_by_user[note.user_id] if s is not sub]
            else:
                sub.failed_count += 1
                retry = True
                errors.append(error or "error")
        if retry and outbox.attempts < MAX_ATTEMPTS:
            outbox.last_error = "; ".join(errors)[:300]
            continue
        outbox.status = OutboxStatus.FAILED if retry else OutboxStatus.SENT
        outbox.last_error = "; ".join(errors)[:300] or None
        finished += 1
    session.commit()
    return finished


def drain_in_background(school_id: uuid.UUID) -> None:
    """BackgroundTasks target (fresh session)."""
    session = get_sessionmaker()()
    try:
        set_tenant(session, school_id)
        drain(session)
    except Exception:
        logger.exception("Push drain failed")
    finally:
        session.close()


def pending_outbox(session: Session) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(NotificationOutbox)
            .where(NotificationOutbox.status == OutboxStatus.PENDING)
        )
        or 0
    )

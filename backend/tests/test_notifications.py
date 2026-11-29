"""Inbox, push subscriptions and the push outbox (brief §8.11; tracker NOT-07)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.notifications import channels
from app.modules.notifications import service as notifications_service
from app.modules.notifications.models import (
    Notification,
    NotificationOutbox,
    OutboxStatus,
    PushSubscription,
)
from app.modules.users.models import Role
from tests.factories import (
    SchoolSet,
    assign_teacher,
    make_class,
    make_school_set,
    make_student,
    parent_headers,
    scoped,
)
from tests.money_helpers import JULY_15, fee_world, pay

SUB = {"endpoint": "https://push.example/send/abc", "keys": {"p256dh": "p" * 20, "auth": "a" * 16}}
JOB = {"X-Job-Token": "dev-only-job-token"}


class FakeChannel:
    def __init__(self, outcome: channels.Outcome) -> None:
        self.outcome = outcome
        self.sent: list[dict[str, Any]] = []

    def send(
        self, target: channels.Target, payload: dict[str, Any]
    ) -> tuple[channels.Outcome, str | None]:
        del target
        self.sent.append(payload)
        return self.outcome, None if self.outcome is channels.Outcome.SENT else "boom"


def test_inbox_read_and_read_all(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    with scoped(db, cast.school):
        notifications_service.notify(
            db, [cast.teacher.id, cast.teacher.id], type="TEST", title="Hello", body="One"
        )
        notifications_service.notify(db, [cast.teacher.id], type="TEST", title="Again", body="Two")
        db.commit()
    teacher = cast.headers(Role.TEACHER)

    inbox = client.get("/api/v1/notifications", headers=teacher).json()
    assert inbox["total"] == 2  # duplicate user ids collapse to one item per notify()
    assert inbox["unread"] == 2
    first = inbox["items"][0]["id"]
    assert client.post(f"/api/v1/notifications/{first}/read", headers=teacher).json()["read_at"]
    assert client.get("/api/v1/notifications", headers=teacher).json()["unread"] == 1
    assert client.post("/api/v1/notifications/read-all", headers=teacher).json() == {"updated": 1}
    other = client.post(
        f"/api/v1/notifications/{first}/read", headers=cast.headers(Role.HEADMASTER)
    )
    assert other.status_code == 404


def test_payment_notifies_the_family(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(db, world.cast.school, world.cls, subjects=[world.math])
    pay(client, world, created.student.id, 300)
    inbox = client.get("/api/v1/notifications", headers=parent_headers(db, created)).json()
    assert inbox["items"][0]["title"] == "Fees received ₹300.00"
    assert "Invoice SVS/2026-27/000001" in inbox["items"][0]["body"]
    assert inbox["items"][0]["deep_link"] == "/fees"


def test_subscribe_upserts_by_endpoint(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    teacher, hm = cast.headers(Role.TEACHER), cast.headers(Role.HEADMASTER)
    assert client.post("/api/v1/push/subscribe", json=SUB, headers=teacher).status_code == 204
    # The same browser later used by the headmaster moves to them.
    assert client.post("/api/v1/push/subscribe", json=SUB, headers=hm).status_code == 204
    assert [s.user_id for s in db.scalars(select(PushSubscription))] == [cast.headmaster.id]
    insecure = {**SUB, "endpoint": "http://push.example/x"}
    assert client.post("/api/v1/push/subscribe", json=insecure, headers=teacher).status_code == 422
    gone = client.request(
        "DELETE", "/api/v1/push/subscribe", json={"endpoint": SUB["endpoint"]}, headers=hm
    )
    assert gone.status_code == 204
    assert db.scalars(select(PushSubscription)).all() == []


def _queue_one(
    client: TestClient, db: Session, code: str = "SVS"
) -> tuple[SchoolSet, Notification]:
    cast = make_school_set(db, code)
    client.post("/api/v1/push/subscribe", json=SUB, headers=cast.headers(Role.TEACHER))
    with scoped(db, cast.school):
        [note] = notifications_service.notify(
            db, [cast.teacher.id], type="TEST", title="Ping", body="x"
        )
        db.commit()
    return cast, note


def test_expired_subscription_is_removed_and_inbox_keeps_the_item(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NOT-07: 404/410 from the push service deletes the subscription."""
    cast, note = _queue_one(client, db)
    fake = FakeChannel(channels.Outcome.GONE)
    monkeypatch.setattr(channels, "get_channel", lambda: fake)

    with scoped(db, cast.school):
        assert notifications_service.drain(db) == 1
    assert len(fake.sent) == 1
    assert fake.sent[0]["title"] == "Ping"
    assert db.scalars(select(PushSubscription)).all() == []
    assert db.scalar(select(Notification).where(Notification.id == note.id)) is not None
    outbox = db.scalar(select(NotificationOutbox))
    assert outbox is not None
    assert outbox.status is OutboxStatus.SENT


def test_transient_failures_retry_three_times_then_give_up(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    cast, _ = _queue_one(client, db)
    monkeypatch.setattr(channels, "get_channel", lambda: FakeChannel(channels.Outcome.RETRY))
    with scoped(db, cast.school):
        assert notifications_service.drain(db) == 0
        assert notifications_service.drain(db) == 0
        assert notifications_service.drain(db) == 1
        assert notifications_service.drain(db) == 0
    outbox = db.scalar(select(NotificationOutbox))
    assert outbox is not None
    assert outbox.status is OutboxStatus.FAILED
    assert outbox.attempts == 3


def test_drain_job_and_push_config(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    cast, _ = _queue_one(client, db)
    fake = FakeChannel(channels.Outcome.SENT)
    monkeypatch.setattr(channels, "get_channel", lambda: fake)
    assert client.post("/api/v1/internal/jobs/drain-outbox").status_code == 401
    result = client.post("/api/v1/internal/jobs/drain-outbox", headers=JOB)
    assert result.json()["schools"] == [{"school_code": "SVS", "count": 1}]
    assert len(fake.sent) == 1
    config = client.get("/api/v1/push/config", headers=cast.headers(Role.STUDENT)).json()
    assert config == {"enabled": False, "public_key": None}


def test_class_notice_notifies_each_family_once(client: TestClient, db: Session) -> None:
    cast = make_school_set(db)
    six = make_class(db, cast.school)
    assign_teacher(db, cast.teacher, six)
    make_student(db, cast.school, six, full_name="Kid A", father_phone="9811100001")
    make_student(db, cast.school, six, full_name="Kid B", father_phone="9811100001")  # sibling
    make_student(db, cast.school, six, full_name="Kid C")
    client.post(
        "/api/v1/notices",
        data={
            "type": "NOTICE",
            "title": "PTM Saturday",
            "audience": "CLASS",
            "class_ids": [str(six.id)],
        },
        headers=cast.headers(Role.TEACHER),
    )
    assert len(db.scalars(select(Notification)).all()) == 2  # two families

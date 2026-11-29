"""Delivery channels behind one interface (brief §4: SMS/WhatsApp could be added later)."""

import json
import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class Outcome(StrEnum):
    SENT = "SENT"
    GONE = "GONE"  # 404/410: the subscription expired; delete it
    RETRY = "RETRY"  # transient: try again later


@dataclass(frozen=True, slots=True)
class Target:
    endpoint: str
    p256dh: str
    auth: str


class Channel(Protocol):
    def send(self, target: Target, payload: dict[str, Any]) -> tuple[Outcome, str | None]: ...


class WebPushChannel:
    """Web Push with VAPID via pywebpush. Disabled (no-op success) without VAPID keys."""

    def send(self, target: Target, payload: dict[str, Any]) -> tuple[Outcome, str | None]:
        settings = get_settings()
        if not settings.vapid_private_key:
            return Outcome.SENT, "push disabled (no VAPID keys)"
        from pywebpush import WebPushException, webpush

        try:
            webpush(
                subscription_info={
                    "endpoint": target.endpoint,
                    "keys": {"p256dh": target.p256dh, "auth": target.auth},
                },
                data=json.dumps(payload),
                vapid_private_key=settings.vapid_private_key,
                vapid_claims={"sub": settings.vapid_subject},
                ttl=24 * 3600,
                timeout=10,
            )
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):
                return Outcome.GONE, f"HTTP {status}"
            return Outcome.RETRY, f"HTTP {status}" if status else type(exc).__name__
        except Exception as exc:  # network errors: retry later
            return Outcome.RETRY, type(exc).__name__
        return Outcome.SENT, None


def get_channel() -> Channel:
    return WebPushChannel()

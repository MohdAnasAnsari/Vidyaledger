"""Small in-memory sliding-window limiter for /auth/* (brief §7: IP rate limit).

One process on Render's free tier, so in-memory is enough. Per-phone lockout in the
auth service is the main brute-force defence; this only slows down floods.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.errors import TooManyRequests


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> bool:
        """Record one hit. False when the key is over its limit."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


def limit_auth_requests(request: Request) -> None:
    limiter: SlidingWindowLimiter = request.app.state.auth_limiter
    client = request.client.host if request.client else "unknown"
    if not limiter.hit(f"{client}:{request.url.path}"):
        raise TooManyRequests()

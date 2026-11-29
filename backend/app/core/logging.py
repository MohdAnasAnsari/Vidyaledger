"""Logging with request ids and phone-number masking (brief §9: no PII in logs)."""

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.context import (
    RequestContext,
    get_request_context,
    reset_request_context,
    set_request_context,
)
from app.core.errors import error_body

_INDIAN_MOBILE = re.compile(r"(?<!\d)([6-9]\d)(\d{6})(\d{2})(?!\d)")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

logger = logging.getLogger("app.request")


def mask_phone(phone: str) -> str:
    """'9876543210' -> '98xxxxxx10'."""
    return _INDIAN_MOBILE.sub(lambda m: f"{m.group(1)}xxxxxx{m.group(3)}", phone)


class _ContextFilter(logging.Filter):
    """Adds request_id to every record and masks any Indian mobile number in the message."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_context().request_id
        message = record.getMessage()
        masked = mask_phone(message)
        if masked != message:
            record.msg, record.args = masked, None
        return True


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s")
    )
    handler.addFilter(_ContextFilter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers[:] = []
        logging.getLogger(name).propagate = True
    # Our middleware logs each request (path only, never the query string).
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID.match(incoming) else uuid.uuid4().hex
        token = set_request_context(
            RequestContext(
                request_id=request_id,
                ip=request.client.host if request.client else None,
                user_agent=(request.headers.get("user-agent") or "")[:300] or None,
            )
        )
        started = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                # Handled here (not by Starlette's outermost 500 handler) so the response
                # can still carry the request id. Never leak the stack trace.
                logger.exception("Unhandled error on %s %s", request.method, request.url.path)
                response = JSONResponse(
                    error_body(
                        "INTERNAL_ERROR",
                        "Something went wrong. Please try again.",
                        {"request_id": request_id},
                    ),
                    status_code=500,
                )
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.info(
                "%s %s -> %s (%.0f ms)",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            reset_request_context(token)

"""Health endpoints.

- ``GET /health``: liveness for Render's health check. No database access, so a paused
  or slow database never makes Render restart a healthy process.
- ``GET /api/v1/health``: readiness, reached through the Vercel rewrite. Pings the
  database and returns 503 when it is unreachable. The frontend's "waking up" state
  polls this endpoint.
"""

import logging
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.core.db import DbSession

logger = logging.getLogger(__name__)


class Liveness(BaseModel):
    status: Literal["ok"]
    version: str


class Readiness(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: Literal["ok", "unreachable"]


root_router = APIRouter(tags=["health"])
router = APIRouter(tags=["health"])


@root_router.get("/health")
def liveness() -> Liveness:
    return Liveness(status="ok", version=__version__)


@router.get(
    "/health",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Readiness}},
)
def readiness(session: DbSession, response: Response) -> Readiness:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("Readiness check: database unreachable (%s)", type(exc).__name__)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Readiness(status="degraded", version=__version__, database="unreachable")
    return Readiness(status="ok", version=__version__, database="ok")

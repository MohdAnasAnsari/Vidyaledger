"""Cron targets. Every job is idempotent, so a retried or duplicated run is harmless."""

import hmac
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel
from sqlalchemy import select, text

from app.core import clock
from app.core.config import get_settings
from app.core.db import DbSession
from app.core.errors import Unauthorized, ValidationFailed
from app.core.tenancy import set_tenant, system_scope
from app.modules.attendance import service as attendance_service
from app.modules.fees import service as fees_service
from app.modules.invoices import service as invoices_service
from app.modules.notifications import service as notifications_service
from app.modules.schools import service as schools_service
from app.modules.schools.models import School, SchoolStatus

logger = logging.getLogger(__name__)


def require_job_token(x_job_token: Annotated[str | None, Header()] = None) -> None:
    expected = get_settings().job_token
    if not x_job_token or not hmac.compare_digest(x_job_token, expected):
        raise Unauthorized("Invalid job token.", code="JOB_TOKEN_INVALID")


router = APIRouter(
    prefix="/internal/jobs", tags=["jobs"], dependencies=[Depends(require_job_token)]
)


class SchoolCount(BaseModel):
    school_code: str
    count: int


class JobResult(BaseModel):
    job: str
    detail: str
    schools: list[SchoolCount]


def _active_schools(session: DbSession) -> list[School]:
    with system_scope(session):
        return list(session.scalars(select(School).where(School.status == SchoolStatus.ACTIVE)))


@router.post("/generate-dues")
def generate_dues(
    session: DbSession,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None,
) -> JobResult:
    """Monthly dues for every school (default: the current IST month)."""
    target = clock.parse_month(month) if month else fees_service.current_month()
    if target > fees_service.current_month():
        raise ValidationFailed("Dues can't be generated for a future month.", code="FUTURE_MONTH")
    counts: list[SchoolCount] = []
    for school in _active_schools(session):
        set_tenant(session, school.id)
        created = fees_service.generate_month(session, target)
        session.commit()
        counts.append(SchoolCount(school_code=school.code, count=len(created)))
    logger.info("generate-dues %s: %s", target, [(c.school_code, c.count) for c in counts])
    return JobResult(job="generate-dues", detail=target.strftime("%Y-%m"), schools=counts)


@router.post("/keepalive")
def keepalive(session: DbSession) -> JobResult:
    """Daily ping that keeps Supabase from pausing; also retries 'PDF pending' invoices."""
    with system_scope(session):
        session.execute(text("SELECT 1"))
    counts: list[SchoolCount] = []
    for school in _active_schools(session):
        set_tenant(session, school.id)
        counts.append(
            SchoolCount(school_code=school.code, count=invoices_service.retry_pending(session))
        )
    return JobResult(job="keepalive", detail="ok", schools=counts)


@router.post("/drain-outbox")
def drain_outbox(session: DbSession) -> JobResult:
    """Send push copies still waiting (large class sends, retries of transient failures)."""
    counts: list[SchoolCount] = []
    for school in _active_schools(session):
        set_tenant(session, school.id)
        sent = 0
        for _ in range(20):  # at most 20 x 50 deliveries per school per run
            done = notifications_service.drain(session)
            sent += done
            if done == 0:
                break
        counts.append(SchoolCount(school_code=school.code, count=sent))
    return JobResult(job="drain-outbox", detail="ok", schools=counts)


@router.post("/monthly-attendance-notify")
def monthly_attendance_notify(
    session: DbSession,
    month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None,
) -> JobResult:
    """'Your attendance report for <month> is ready' (default: last month). Once per month per
    school, so the daily cron can call it every day."""
    target = (
        clock.parse_month(month)
        if month
        else clock.add_months(clock.month_start(clock.today_ist()), -1)
    )
    counts: list[SchoolCount] = []
    for school in _active_schools(session):
        set_tenant(session, school.id)
        if not schools_service.is_enabled(session, "attendance_students"):
            counts.append(SchoolCount(school_code=school.code, count=0))
            continue
        sent = attendance_service.notify_month_reports(session, target)
        counts.append(SchoolCount(school_code=school.code, count=sent))
    return JobResult(
        job="monthly-attendance-notify", detail=target.strftime("%Y-%m"), schools=counts
    )

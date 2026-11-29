from datetime import datetime

from sqlalchemy import DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import TenantScoped, UUIDPrimaryKey


class JobRun(UUIDPrimaryKey, TenantScoped, Base):
    """Marks a once-per-period job as done for a school, so re-runs are no-ops."""

    __tablename__ = "job_runs"

    job: Mapped[str] = mapped_column(String(60))
    run_key: Mapped[str] = mapped_column(String(40))  # e.g. the month "2026-07"
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("school_id", "job", "run_key"),)

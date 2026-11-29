"""Time helpers. Business dates are Asia/Kolkata; timestamps are stored in UTC (brief §0.7).

Always call through the module (``clock.utcnow()``) so tests can freeze time by
monkeypatching ``app.core.clock.utcnow``.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def utcnow() -> datetime:
    return datetime.now(UTC)


def now_ist() -> datetime:
    return utcnow().astimezone(IST)


def today_ist() -> date:
    return now_ist().date()


def month_start(value: date) -> date:
    return value.replace(day=1)


def add_months(value: date, months: int) -> date:
    """First day of the month `months` away from `value`'s month."""
    index = value.year * 12 + (value.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def parse_month(value: str) -> date:
    """'2026-04' -> date(2026, 4, 1). Raises ValueError on bad input."""
    year_text, _, month_text = value.partition("-")
    if len(year_text) != 4 or len(month_text) != 2:
        raise ValueError("month must look like YYYY-MM")
    return date(int(year_text), int(month_text), 1)


def format_month(value: date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def financial_year(value: date) -> str:
    """Indian financial year (April-March) label, e.g. 2026-27."""
    start = value.year if value.month >= 4 else value.year - 1
    return f"{start}-{(start + 1) % 100:02d}"

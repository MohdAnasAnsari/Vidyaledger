import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from sqlalchemy import Select, distinct, func, or_, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import ValidationFailed
from app.core.pagination import PageParams
from app.modules.academics import service as academics_service
from app.modules.academics.models import SchoolClass
from app.modules.attendance import service as attendance_service
from app.modules.attendance.models import AttendanceStatus, StudentAttendance, TeacherAttendance
from app.modules.fees import service as fees_service
from app.modules.fees.models import DueStatus, FeeDue
from app.modules.payments.models import Payment, PaymentStatus
from app.modules.schools import service as schools_service
from app.modules.students.models import Student, StudentStatus
from app.modules.upi import service as upi_service
from app.modules.users import service as users_service
from app.modules.users.models import Role, User

OPEN = (DueStatus.DUE, DueStatus.PARTIAL)
_OUTSTANDING = FeeDue.final_amount_paise - FeeDue.paid_amount_paise


# ------------------------------------------------------------------ dashboard


@dataclass
class FeesCard:
    billed_paise: int
    collected_paise: int  # paid against this month's dues
    pending_paise: int  # this month's dues still open
    received_paise: int  # money received this month (any month's dues)
    outstanding_paise: int  # every open due, all months


@dataclass
class AttendanceCard:
    off_reason: str | None
    active_students: int
    marked: int
    present: int
    absent: int
    leave: int
    half_day: int
    percentage: float | None
    classes_marked: int
    classes_total: int


@dataclass
class TeachersCard:
    marked: int
    total: int


@dataclass
class Dashboard:
    month: date
    fees: FeesCard
    defaulters: int
    defaulter_months: int
    attendance_today: AttendanceCard | None
    teachers_today: TeachersCard | None
    pending_claims: int | None


def _scalar_int(session: Session, stmt: Select[Any]) -> int:
    return int(session.scalar(stmt) or 0)


def fees_card(session: Session, month: date) -> FeesCard:
    billed, collected, pending = session.execute(
        select(
            func.coalesce(func.sum(FeeDue.final_amount_paise), 0),
            func.coalesce(func.sum(FeeDue.paid_amount_paise), 0),
            func.coalesce(
                func.sum(_OUTSTANDING).filter(FeeDue.status.in_(OPEN)),
                0,
            ),
        ).where(FeeDue.month == month, FeeDue.status != DueStatus.VOID)
    ).one()
    received = _scalar_int(
        session,
        select(func.sum(Payment.amount_paise)).where(
            Payment.status == PaymentStatus.ACTIVE,
            Payment.paid_on >= month,
            Payment.paid_on < clock.add_months(month, 1),
        ),
    )
    outstanding = _scalar_int(
        session, select(func.sum(_OUTSTANDING)).where(FeeDue.status.in_(OPEN))
    )
    return FeesCard(int(billed), int(collected), int(pending), received, outstanding)


def attendance_card(session: Session, today: date) -> AttendanceCard:
    counts = {
        status: int(n)
        for status, n in session.execute(
            select(StudentAttendance.status, func.count())
            .where(StudentAttendance.date == today)
            .group_by(StudentAttendance.status)
        ).tuples()
    }
    marked = sum(counts.values())
    present = counts.get(AttendanceStatus.PRESENT, 0)
    half = counts.get(AttendanceStatus.HALF_DAY, 0)
    on_roll = (
        Student.status == StudentStatus.ACTIVE,
        Student.deleted_at.is_(None),
        Student.join_date <= today,
    )
    settings = schools_service.get_settings(session)
    holidays = attendance_service.holidays_between(session, today, today)
    return AttendanceCard(
        off_reason=attendance_service.off_reason(settings, holidays, today),
        active_students=_scalar_int(session, select(func.count(Student.id)).where(*on_roll)),
        marked=marked,
        present=present,
        absent=counts.get(AttendanceStatus.ABSENT, 0),
        leave=counts.get(AttendanceStatus.LEAVE, 0),
        half_day=half,
        percentage=round(100 * (present + 0.5 * half) / marked, 1) if marked else None,
        classes_marked=_scalar_int(
            session,
            select(func.count(distinct(StudentAttendance.class_id))).where(
                StudentAttendance.date == today
            ),
        ),
        classes_total=_scalar_int(
            session, select(func.count(distinct(Student.class_id))).where(*on_roll)
        ),
    )


def teachers_card(session: Session, today: date) -> TeachersCard:
    return TeachersCard(
        marked=_scalar_int(
            session,
            select(func.count(TeacherAttendance.id)).where(TeacherAttendance.date == today),
        ),
        total=_scalar_int(
            session,
            select(func.count(User.id)).where(
                User.role == Role.TEACHER, User.is_active.is_(True), User.deleted_at.is_(None)
            ),
        ),
    )


def dashboard(session: Session, defaulter_months: int) -> Dashboard:
    """HM home. Generates this month's dues first if the cron hasn't yet (brief §8.3)."""
    month = fees_service.current_month()
    if fees_service.generate_month(session, month):
        session.commit()
    today = clock.today_ist()
    flags = schools_service.get_flags(session)
    return Dashboard(
        month=month,
        fees=fees_card(session, month),
        defaulters=_scalar_int(
            session,
            select(func.count()).select_from(_defaulter_totals(defaulter_months)),
        ),
        defaulter_months=defaulter_months,
        attendance_today=attendance_card(session, today) if flags["attendance_students"] else None,
        teachers_today=teachers_card(session, today) if flags["attendance_teachers"] else None,
        pending_claims=upi_service.pending_count(session) if flags["upi_pay_link"] else None,
    )


# ------------------------------------------------------------------ class fee view

DueFilter = Literal["PAID", "PARTIAL", "DUE", "WAIVED", "NONE"]


def _class_roll(class_id: uuid.UUID, month: date) -> Select[tuple[Student]]:
    """Students on the class roll during `month` (joined by then, not left before it)."""
    return select(Student).where(
        Student.class_id == class_id,
        Student.deleted_at.is_(None),
        Student.status.in_([StudentStatus.ACTIVE, StudentStatus.LEFT]),
        Student.join_date < clock.add_months(month, 1),
        or_(Student.leave_date.is_(None), Student.leave_date >= month),
    )


@dataclass
class ClassFeeRow:
    student: Student
    due: FeeDue | None
    total_pending_paise: int
    added_by_name: str | None


@dataclass
class ClassFeeSummary:
    students: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    billed_paise: int = 0
    paid_paise: int = 0
    balance_paise: int = 0


@dataclass
class ClassFees:
    school_class: SchoolClass
    month: date
    rows: list[ClassFeeRow]
    total: int
    summary: ClassFeeSummary
    added_by_options: list[tuple[uuid.UUID, str]]


def class_fees(
    session: Session,
    params: PageParams,
    *,
    class_id: uuid.UUID,
    month: date,
    status: DueFilter | None,
    added_by: uuid.UUID | None,
) -> ClassFees:
    school_class = academics_service.get_class(session, class_id)
    if month == fees_service.current_month() and fees_service.generate_month(session, month):
        session.commit()
    roll = _class_roll(class_id, month)
    month_due = (
        select(FeeDue.student_id, FeeDue.status)
        .where(FeeDue.month == month, FeeDue.status != DueStatus.VOID)
        .subquery()
    )

    # Summary over the whole class (filters apply to the list only).
    summary = ClassFeeSummary(
        students=_scalar_int(session, select(func.count()).select_from(roll.subquery()))
    )
    for due_status, n, billed, paid in session.execute(
        select(
            FeeDue.status,
            func.count(),
            func.sum(FeeDue.final_amount_paise),
            func.sum(FeeDue.paid_amount_paise),
        )
        .where(
            FeeDue.month == month,
            FeeDue.status != DueStatus.VOID,
            FeeDue.student_id.in_(roll.with_only_columns(Student.id)),
        )
        .group_by(FeeDue.status)
    ).tuples():
        summary.counts[due_status.value] = int(n)
        summary.billed_paise += int(billed or 0)
        summary.paid_paise += int(paid or 0)
    summary.counts["NONE"] = summary.students - sum(summary.counts.values())
    summary.balance_paise = summary.billed_paise - summary.paid_paise

    creators = set(
        session.scalars(roll.with_only_columns(distinct(Student.created_by)).order_by(None))
    )
    names = users_service.full_names(session, {c for c in creators if c is not None})
    options = sorted(names.items(), key=lambda kv: kv[1])

    stmt = roll.outerjoin(month_due, month_due.c.student_id == Student.id)
    if status == "NONE":
        stmt = stmt.where(month_due.c.student_id.is_(None))
    elif status is not None:
        stmt = stmt.where(month_due.c.status == DueStatus(status))
    if added_by is not None:
        stmt = stmt.where(Student.created_by == added_by)
    total = _scalar_int(session, select(func.count()).select_from(stmt.subquery()))
    students = list(
        session.scalars(
            stmt.order_by(Student.roll_no.asc().nulls_last(), Student.full_name)
            .limit(params.limit)
            .offset(params.offset)
        )
    )
    ids = [s.id for s in students]
    dues = {
        d.student_id: d
        for d in session.scalars(
            select(FeeDue).where(
                FeeDue.month == month, FeeDue.status != DueStatus.VOID, FeeDue.student_id.in_(ids)
            )
        )
    }
    pending = {
        sid: int(amount)
        for sid, amount in session.execute(
            select(FeeDue.student_id, func.sum(_OUTSTANDING))
            .where(FeeDue.status.in_(OPEN), FeeDue.student_id.in_(ids))
            .group_by(FeeDue.student_id)
        ).tuples()
    }
    rows = [
        ClassFeeRow(
            student=s,
            due=dues.get(s.id),
            total_pending_paise=pending.get(s.id, 0),
            added_by_name=names.get(s.created_by) if s.created_by else None,
        )
        for s in students
    ]
    return ClassFees(school_class, month, rows, total, summary, options)


# ------------------------------------------------------------------ defaulters


def _defaulter_totals(older_than_months: int) -> Any:
    """Per student: open dues, oldest open month and pending total, for students whose oldest
    open due is at least `older_than_months` months old."""
    cutoff = clock.add_months(fees_service.current_month(), -older_than_months)
    return (
        select(
            FeeDue.student_id.label("student_id"),
            func.min(FeeDue.month).label("oldest_month"),
            func.count(FeeDue.id).label("open_months"),
            func.sum(_OUTSTANDING).label("pending_paise"),
        )
        .join(Student, Student.id == FeeDue.student_id)
        .where(FeeDue.status.in_(OPEN), Student.deleted_at.is_(None))
        .group_by(FeeDue.student_id)
        .having(func.min(FeeDue.month) <= cutoff)
        .subquery()
    )


@dataclass
class DefaulterRow:
    student: Student
    class_label: str
    oldest_month: date
    open_months: int
    pending_paise: int


def defaulters(
    session: Session,
    params: PageParams | None,
    *,
    older_than_months: int,
    class_id: uuid.UUID | None,
) -> tuple[list[DefaulterRow], int, int]:
    """(rows, total rows, total pending). `params=None` returns every row (CSV export)."""
    if older_than_months < 1:
        raise ValidationFailed("Choose at least 1 month.", code="INVALID_MONTHS")
    totals = _defaulter_totals(older_than_months)
    stmt = select(
        Student, totals.c.oldest_month, totals.c.open_months, totals.c.pending_paise
    ).join(totals, totals.c.student_id == Student.id)
    if class_id is not None:
        stmt = stmt.where(Student.class_id == class_id)
    matching = stmt.subquery()
    count, pending = session.execute(
        select(func.count(), func.coalesce(func.sum(matching.c.pending_paise), 0)).select_from(
            matching
        )
    ).one()
    stmt = stmt.order_by(totals.c.pending_paise.desc(), Student.full_name)
    if params is not None:
        stmt = stmt.limit(params.limit).offset(params.offset)
    rows = session.execute(stmt).tuples().all()
    labels = class_labels(session, {s.class_id for s, *_ in rows})
    return (
        [
            DefaulterRow(s, labels.get(s.class_id, ""), oldest, int(n), int(amount))
            for s, oldest, n, amount in rows
        ],
        int(count),
        int(pending),
    )


def class_labels(session: Session, class_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not class_ids:
        return {}
    return {
        c.id: c.label
        for c in session.scalars(select(SchoolClass).where(SchoolClass.id.in_(class_ids)))
    }

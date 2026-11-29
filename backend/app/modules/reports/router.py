import uuid
from datetime import date, timedelta
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import select

from app.core import clock
from app.core.db import DbSession
from app.core.errors import ValidationFailed
from app.core.pagination import Paging
from app.modules.attendance import service as attendance_service
from app.modules.invoices.models import Invoice
from app.modules.payments.models import Payment
from app.modules.reports import service
from app.modules.reports.export import csv_response, rupees
from app.modules.students.models import Student, StudentStatus
from app.modules.users import service as users_service
from app.modules.users.deps import HeadmasterUser, StaffUser, require_feature

router = APIRouter(prefix="/reports", tags=["reports"])
exports_router = APIRouter(prefix="/exports", tags=["reports"])

MonthQ = Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
DefaulterMonths = Annotated[int, Query(ge=1, le=24)]


def _month(value: str | None) -> date:
    return clock.parse_month(value) if value else clock.month_start(clock.today_ist())


# ------------------------------------------------------------------ dashboard


class FeesCardOut(BaseModel):
    billed_paise: int
    collected_paise: int
    pending_paise: int
    received_paise: int
    outstanding_paise: int


class AttendanceCardOut(BaseModel):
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


class TeachersCardOut(BaseModel):
    marked: int
    total: int


class DashboardOut(BaseModel):
    month: date
    fees: FeesCardOut
    defaulters: int
    defaulter_months: int
    attendance_today: AttendanceCardOut | None
    teachers_today: TeachersCardOut | None
    pending_claims: int | None


@router.get("/dashboard")
def dashboard(
    _: HeadmasterUser, session: DbSession, defaulter_months: DefaulterMonths = 1
) -> DashboardOut:
    d = service.dashboard(session, defaulter_months)
    return DashboardOut(
        month=d.month,
        fees=FeesCardOut(**d.fees.__dict__),
        defaulters=d.defaulters,
        defaulter_months=d.defaulter_months,
        attendance_today=AttendanceCardOut(**d.attendance_today.__dict__)
        if d.attendance_today
        else None,
        teachers_today=TeachersCardOut(**d.teachers_today.__dict__) if d.teachers_today else None,
        pending_claims=d.pending_claims,
    )


# ------------------------------------------------------------------ class fee view


class ClassFeeRowOut(BaseModel):
    student_id: uuid.UUID
    full_name: str
    roll_no: int | None
    father_name: str
    student_status: StudentStatus
    status: service.DueFilter
    amount_paise: int
    paid_paise: int
    balance_paise: int
    total_pending_paise: int
    added_by_name: str | None


class Option(BaseModel):
    id: uuid.UUID
    name: str


class ClassFeeSummaryOut(BaseModel):
    students: int
    counts: dict[str, int]
    billed_paise: int
    paid_paise: int
    balance_paise: int


class ClassFeesOut(BaseModel):
    class_id: uuid.UUID
    class_label: str
    month: date
    items: list[ClassFeeRowOut]
    page: int
    limit: int
    total: int
    summary: ClassFeeSummaryOut
    added_by_options: list[Option]


@router.get("/class-fees")
def class_fees(
    _: StaffUser,
    session: DbSession,
    paging: Paging,
    class_id: uuid.UUID,
    month: MonthQ = None,
    status: service.DueFilter | None = None,
    added_by: uuid.UUID | None = None,
) -> ClassFeesOut:
    """The main fee screen: one class, one month, each student's status (teachers read-only)."""
    result = service.class_fees(
        session,
        paging,
        class_id=class_id,
        month=_month(month),
        status=status,
        added_by=added_by,
    )
    items = []
    for row in result.rows:
        due = row.due
        items.append(
            ClassFeeRowOut(
                student_id=row.student.id,
                full_name=row.student.full_name,
                roll_no=row.student.roll_no,
                father_name=row.student.father_name,
                student_status=row.student.status,
                status=cast(service.DueFilter, due.status.value) if due else "NONE",
                amount_paise=due.final_amount_paise if due else 0,
                paid_paise=due.paid_amount_paise if due else 0,
                balance_paise=due.outstanding_paise if due else 0,
                total_pending_paise=row.total_pending_paise,
                added_by_name=row.added_by_name,
            )
        )
    return ClassFeesOut(
        class_id=result.school_class.id,
        class_label=result.school_class.label,
        month=result.month,
        items=items,
        page=paging.page,
        limit=paging.limit,
        total=result.total,
        summary=ClassFeeSummaryOut(**result.summary.__dict__),
        added_by_options=[Option(id=i, name=n) for i, n in result.added_by_options],
    )


# ------------------------------------------------------------------ defaulters


class DefaulterOut(BaseModel):
    student_id: uuid.UUID
    full_name: str
    roll_no: int | None
    class_label: str
    father_name: str
    father_phone: str
    student_status: StudentStatus
    oldest_month: date
    open_months: int
    pending_paise: int


class DefaultersOut(BaseModel):
    items: list[DefaulterOut]
    page: int
    limit: int
    total: int
    total_pending_paise: int
    older_than_months: int


@router.get("/defaulters")
def defaulters(
    _: StaffUser,
    session: DbSession,
    paging: Paging,
    older_than_months: DefaulterMonths = 1,
    class_id: uuid.UUID | None = None,
) -> DefaultersOut:
    """Students whose oldest unpaid month is at least N months old, biggest balance first."""
    rows, total, pending = service.defaulters(
        session, paging, older_than_months=older_than_months, class_id=class_id
    )
    return DefaultersOut(
        items=[
            DefaulterOut(
                student_id=r.student.id,
                full_name=r.student.full_name,
                roll_no=r.student.roll_no,
                class_label=r.class_label,
                father_name=r.student.father_name,
                father_phone=r.student.father_phone,
                student_status=r.student.status,
                oldest_month=r.oldest_month,
                open_months=r.open_months,
                pending_paise=r.pending_paise,
            )
            for r in rows
        ],
        page=paging.page,
        limit=paging.limit,
        total=total,
        total_pending_paise=pending,
        older_than_months=older_than_months,
    )


# ------------------------------------------------------------------ CSV exports (HM only)


def _stamp() -> str:
    return clock.today_ist().isoformat()


@exports_router.get("/defaulters.csv")
def export_defaulters(
    _: HeadmasterUser,
    session: DbSession,
    older_than_months: DefaulterMonths = 1,
    class_id: uuid.UUID | None = None,
) -> Response:
    rows, _total, _pending = service.defaulters(
        session, None, older_than_months=older_than_months, class_id=class_id
    )
    return csv_response(
        f"defaulters-{_stamp()}.csv",
        [
            "Class",
            "Roll",
            "Student",
            "Father",
            "Father phone",
            "Status",
            "Oldest unpaid month",
            "Unpaid months",
            "Pending (Rs)",
        ],
        (
            [
                r.class_label,
                r.student.roll_no,
                r.student.full_name,
                r.student.father_name,
                r.student.father_phone,
                r.student.status.value,
                r.oldest_month.strftime("%Y-%m"),
                r.open_months,
                rupees(r.pending_paise),
            ]
            for r in rows
        ),
    )


@exports_router.get("/students.csv")
def export_students(
    _: HeadmasterUser,
    session: DbSession,
    status: StudentStatus | None = None,
    class_id: uuid.UUID | None = None,
) -> Response:
    stmt = select(Student).where(Student.deleted_at.is_(None))
    if status is not None:
        stmt = stmt.where(Student.status == status)
    if class_id is not None:
        stmt = stmt.where(Student.class_id == class_id)
    students = list(
        session.scalars(
            stmt.order_by(Student.class_id, Student.roll_no.nulls_last(), Student.full_name)
        )
    )
    labels = service.class_labels(session, {s.class_id for s in students})
    creators = users_service.full_names(
        session, {s.created_by for s in students if s.created_by is not None}
    )
    return csv_response(
        f"students-{_stamp()}.csv",
        [
            "Class",
            "Roll",
            "Student",
            "Father",
            "Father phone",
            "Student phone",
            "Date of birth",
            "Address",
            "Status",
            "Joined",
            "Left",
            "Source",
            "Added by",
            "Consent at",
        ],
        (
            [
                labels.get(s.class_id, ""),
                s.roll_no,
                s.full_name,
                s.father_name,
                s.father_phone,
                s.student_phone,
                s.dob,
                s.address,
                s.status.value,
                s.join_date,
                s.leave_date,
                s.source.value,
                creators.get(s.created_by) if s.created_by else "System",
                s.consent_given_at.isoformat() if s.consent_given_at else None,
            ]
            for s in students
        ),
    )


@exports_router.get("/payments.csv")
def export_payments(
    _: HeadmasterUser,
    session: DbSession,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> Response:
    """Default: this month so far. At most one year per file."""
    today = clock.today_ist()
    start = from_ or clock.month_start(today)
    end = to or today
    if end < start or (end - start) > timedelta(days=366):
        raise ValidationFailed("Choose a date range of up to one year.", code="INVALID_RANGE")
    rows = (
        session.execute(
            select(Payment, Student, Invoice.invoice_no)
            .join(Student, Student.id == Payment.student_id)
            .outerjoin(Invoice, Invoice.payment_id == Payment.id)
            .where(Payment.paid_on >= start, Payment.paid_on <= end)
            .order_by(Payment.paid_on, Payment.created_at)
        )
        .tuples()
        .all()
    )
    labels = service.class_labels(session, {s.class_id for _, s, _ in rows})
    people = users_service.full_names(session, {p.recorded_by for p, _, _ in rows})
    return csv_response(
        f"payments-{start.isoformat()}-to-{end.isoformat()}.csv",
        [
            "Paid on",
            "Invoice no",
            "Class",
            "Roll",
            "Student",
            "Amount (Rs)",
            "Mode",
            "Reference",
            "Status",
            "Void reason",
            "Recorded by",
            "Note",
        ],
        (
            [
                p.paid_on,
                invoice_no,
                labels.get(s.class_id, ""),
                s.roll_no,
                s.full_name,
                rupees(p.amount_paise),
                p.mode.value,
                p.reference,
                p.status.value,
                p.void_reason,
                people.get(p.recorded_by),
                p.note,
            ]
            for p, s, invoice_no in rows
        ),
    )


@exports_router.get(
    "/attendance.csv", dependencies=[Depends(require_feature("attendance_students"))]
)
def export_attendance(
    _: HeadmasterUser,
    session: DbSession,
    month: MonthQ = None,
    class_id: uuid.UUID | None = None,
) -> Response:
    """Register layout: one row per student, one column per day, then the month's totals."""
    target = _month(month)
    stmt = select(Student).where(
        Student.deleted_at.is_(None),
        Student.status.in_([StudentStatus.ACTIVE, StudentStatus.LEFT]),
        Student.join_date < clock.add_months(target, 1),
    )
    if class_id is not None:
        stmt = stmt.where(Student.class_id == class_id)
    students = [
        s
        for s in session.scalars(
            stmt.order_by(Student.class_id, Student.roll_no.nulls_last(), Student.full_name)
        )
        if s.leave_date is None or s.leave_date >= target
    ]
    months = attendance_service.students_months(session, students, target)
    labels = service.class_labels(session, {s.class_id for s in students})
    letters = {"PRESENT": "P", "ABSENT": "A", "LEAVE": "L", "HALF_DAY": "H"}
    days = [c.day for c in months[0].days] if months else []
    header = [
        "Class",
        "Roll",
        "Student",
        *[str(d.day) for d in days],
        "Working days",
        "Present",
        "Absent",
        "Leave",
        "Half day",
        "Not marked",
        "%",
    ]

    def row(m: attendance_service.StudentMonth) -> list[object]:
        cells: list[object] = []
        for c in m.days:
            if c.status is not None:
                cells.append(letters[c.status.value])
            elif c.off and c.in_range:
                cells.append("off")
            else:
                cells.append("")
        s = m.summary
        return [
            labels.get(m.student.class_id, ""),
            m.student.roll_no,
            m.student.full_name,
            *cells,
            s.working_days,
            s.present,
            s.absent,
            s.leave,
            s.half_day,
            s.not_marked,
            s.percentage if s.percentage is not None else "",
        ]

    return csv_response(
        f"attendance-{target.strftime('%Y-%m')}.csv", header, (row(m) for m in months)
    )

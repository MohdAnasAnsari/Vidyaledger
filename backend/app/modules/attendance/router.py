import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core import clock
from app.core.db import DbSession
from app.core.errors import Forbidden
from app.modules.attendance import service
from app.modules.attendance.models import AttendanceStatus, TeacherSource
from app.modules.invoices.pdf import render_pdf
from app.modules.students import service as students_service
from app.modules.users.deps import (
    AuthUser,
    HeadmasterUser,
    StaffUser,
    TeacherOnlyUser,
    require_feature,
)
from app.modules.users.models import Role, User

# Alias: fields named `date` with a default would shadow the type inside the class body.
DateT = date
MonthQ = Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]

students_router = APIRouter(
    prefix="/attendance/students",
    tags=["attendance"],
    dependencies=[Depends(require_feature("attendance_students"))],
)
teachers_router = APIRouter(
    prefix="/attendance/teachers",
    tags=["attendance"],
    dependencies=[Depends(require_feature("attendance_teachers"))],
)
holidays_router = APIRouter(prefix="/holidays", tags=["attendance"])


def _month(value: str | None) -> date:
    return clock.parse_month(value) if value else clock.month_start(clock.today_ist())


# ------------------------------------------------------------------ schemas


class RosterRow(BaseModel):
    student_id: uuid.UUID
    full_name: str
    roll_no: int | None
    status: AttendanceStatus | None


class RosterOut(BaseModel):
    class_id: uuid.UUID
    date: date
    off_reason: str | None
    editable: bool
    rows: list[RosterRow]


class BulkEntry(BaseModel):
    student_id: uuid.UUID
    status: AttendanceStatus


class BulkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: uuid.UUID
    date: date
    entries: list[BulkEntry] = Field(min_length=1, max_length=200)
    override_holiday: bool = False


class BulkOut(BaseModel):
    created: int
    changed: int
    unchanged: int


class DayOut(BaseModel):
    date: date
    status: AttendanceStatus | None
    off: str | None
    in_range: bool


class SummaryOut(BaseModel):
    working_days: int
    present: int
    absent: int
    leave: int
    half_day: int
    not_marked: int
    percentage: float | None


class StudentReportOut(BaseModel):
    student_id: uuid.UUID
    month: str
    days: list[DayOut]
    summary: SummaryOut


class TeacherDayOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    date: date
    status: AttendanceStatus
    check_in_at: datetime | None
    source: TeacherSource
    note: str | None


class TeacherDayCell(BaseModel):
    date: date
    status: AttendanceStatus | None
    source: TeacherSource | None
    check_in_at: datetime | None
    note: str | None
    off: str | None


class TeacherMonthOut(BaseModel):
    teacher_id: uuid.UUID
    teacher_name: str
    days: list[TeacherDayCell]
    summary: SummaryOut


class HmDayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: AttendanceStatus
    note: Annotated[str, Field(max_length=300)] | None = None


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Annotated[str, Field(max_length=300)] | None = None
    date: DateT | None = None


class CheckInOut(TeacherDayOut):
    already_marked: bool


class HolidayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    name: Annotated[str, Field(min_length=2, max_length=120)]


class HolidayOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    date: date
    name: str


def _summary(s: service.MonthSummary) -> SummaryOut:
    return SummaryOut(
        working_days=s.working_days,
        present=s.present,
        absent=s.absent,
        leave=s.leave,
        half_day=s.half_day,
        not_marked=s.not_marked,
        percentage=s.percentage,
    )


# ------------------------------------------------------------------ students


class ClassTodayOut(BaseModel):
    class_id: uuid.UUID
    label: str
    students: int
    marked: int


class TodayOut(BaseModel):
    date: date
    off_reason: str | None
    classes: list[ClassTodayOut]


@students_router.get("/today")
def classes_today(user: StaffUser, session: DbSession) -> TodayOut:
    reason, rows = service.classes_today(session, user)
    return TodayOut(
        date=clock.today_ist(),
        off_reason=reason,
        classes=[
            ClassTodayOut(
                class_id=r.school_class.id,
                label=r.school_class.label,
                students=r.students,
                marked=r.marked,
            )
            for r in rows
        ],
    )


@students_router.get("")
def class_roster(
    class_id: uuid.UUID,
    user: StaffUser,
    session: DbSession,
    date_: Annotated[date | None, Query(alias="date")] = None,
) -> RosterOut:
    day = date_ or clock.today_ist()
    roster = service.roster(session, user, class_id, day)
    return RosterOut(
        class_id=roster.class_id,
        date=roster.day,
        off_reason=roster.off_reason,
        editable=roster.editable,
        rows=[
            RosterRow(
                student_id=e.student.id,
                full_name=e.student.full_name,
                roll_no=e.student.roll_no,
                status=e.status,
            )
            for e in roster.entries
        ],
    )


@students_router.post("/bulk")
def mark_bulk(data: BulkIn, user: StaffUser, session: DbSession) -> BulkOut:
    result = service.save_bulk(
        session,
        user,
        data.class_id,
        data.date,
        [(e.student_id, e.status) for e in data.entries],
        override_off_day=data.override_holiday,
    )
    return BulkOut(created=result.created, changed=result.changed, unchanged=result.unchanged)


@students_router.get("/{student_id}/report", response_model=None)
def student_report(
    student_id: uuid.UUID,
    user: AuthUser,
    session: DbSession,
    month: MonthQ = None,
    format: Literal["json", "pdf"] = "json",
) -> StudentReportOut | Response:
    """Monthly attendance, generated on demand (never stored, brief §9). Students: own child."""
    student = students_service.ensure_can_view(session, user, student_id)
    data = service.student_month(session, student, _month(month))
    if format == "pdf":
        pdf = render_pdf("attendance_report.html", service.report_context(session, data))
        name = f"attendance-{data.month.strftime('%Y-%m')}-{student.roll_no or student.id}.pdf"
        return Response(
            pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{name}"'},
        )
    return StudentReportOut(
        student_id=student.id,
        month=data.month.strftime("%Y-%m"),
        days=[
            DayOut(date=c.day, status=c.status, off=c.off, in_range=c.in_range) for c in data.days
        ],
        summary=_summary(data.summary),
    )


# ------------------------------------------------------------------ teachers


@teachers_router.post("/check-in", status_code=status.HTTP_201_CREATED)
def check_in(user: TeacherOnlyUser, session: DbSession, response: Response) -> CheckInOut:
    """'Mark present' for today. No body: the server decides the date and time (TAT-02)."""
    row, created = service.check_in(session, user)
    if not created:
        response.status_code = status.HTTP_200_OK
    return CheckInOut(**TeacherDayOut.model_validate(row).model_dump(), already_marked=not created)


@teachers_router.get("/me/today")
def my_today(user: StaffUser, session: DbSession) -> TeacherDayOut | None:
    row = service.today_record(session, user.id)
    return TeacherDayOut.model_validate(row) if row else None


@teachers_router.patch("/me/note")
def my_note(data: NoteIn, user: StaffUser, session: DbSession) -> TeacherDayOut:
    if user.role is not Role.TEACHER:
        raise Forbidden()
    row = service.set_own_note(session, user, data.date or clock.today_ist(), data.note)
    return TeacherDayOut.model_validate(row)


@teachers_router.put("/{teacher_id}/{day}")
def hm_set_day(
    teacher_id: uuid.UUID, day: date, data: HmDayIn, user: HeadmasterUser, session: DbSession
) -> TeacherDayOut:
    row = service.hm_set_day(session, user.actor, teacher_id, day, data.status, data.note)
    return TeacherDayOut.model_validate(row)


@teachers_router.get("")
def teachers_month(
    user: StaffUser,
    session: DbSession,
    month: MonthQ = None,
    teacher_id: uuid.UUID | None = None,
) -> list[TeacherMonthOut]:
    """HM: every teacher (or one). Teacher: only their own month."""
    stmt = select(User).where(User.role == Role.TEACHER, User.deleted_at.is_(None))
    if user.role is Role.TEACHER:
        stmt = stmt.where(User.id == user.id)
    elif teacher_id:
        stmt = stmt.where(User.id == teacher_id)
    teachers = list(session.scalars(stmt.order_by(User.full_name)))
    months = service.teacher_months(session, teachers, _month(month))
    return [
        TeacherMonthOut(
            teacher_id=m.teacher_id,
            teacher_name=m.teacher_name,
            days=[
                TeacherDayCell(
                    date=d,
                    status=r.status if r else None,
                    source=r.source if r else None,
                    check_in_at=r.check_in_at if r else None,
                    note=r.note if r else None,
                    off=off,
                )
                for d, r, off in m.days
            ],
            summary=_summary(m.summary),
        )
        for m in months
    ]


# ------------------------------------------------------------------ holidays


@holidays_router.get("")
def list_holidays(
    _: AuthUser, session: DbSession, year: Annotated[int | None, Query(ge=2000, le=2100)] = None
) -> list[HolidayOut]:
    return [
        HolidayOut.model_validate(h)
        for h in service.list_holidays(session, year or clock.today_ist().year)
    ]


@holidays_router.post("", status_code=status.HTTP_201_CREATED)
def create_holiday(data: HolidayIn, user: HeadmasterUser, session: DbSession) -> HolidayOut:
    return HolidayOut.model_validate(
        service.create_holiday(session, user.actor, data.date, data.name)
    )


@holidays_router.delete("/{holiday_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_holiday(holiday_id: uuid.UUID, user: HeadmasterUser, session: DbSession) -> None:
    service.delete_holiday(session, user.actor, holiday_id)

"""Attendance rules (brief §8.7, §8.8)."""

import calendar
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.audit import Actor
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.tenancy import current_tenant
from app.modules.academics import service as academics_service
from app.modules.academics.models import SchoolClass
from app.modules.attendance.models import (
    AttendanceStatus,
    Holiday,
    StudentAttendance,
    TeacherAttendance,
    TeacherSource,
)
from app.modules.jobs.models import JobRun
from app.modules.notifications import service as notifications_service
from app.modules.schools import service as schools_service
from app.modules.schools.schemas import SchoolSettingsData
from app.modules.students import service as students_service
from app.modules.students.models import Student, StudentStatus
from app.modules.users.deps import CurrentUser
from app.modules.users.models import Role, User

WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


def month_bounds(month: date) -> tuple[date, date]:
    last = calendar.monthrange(month.year, month.month)[1]
    return month, month.replace(day=last)


def holidays_between(session: Session, start: date, end: date) -> dict[date, str]:
    rows = session.scalars(select(Holiday).where(Holiday.date >= start, Holiday.date <= end))
    return {h.date: h.name for h in rows}


def off_reason(settings: SchoolSettingsData, holidays: dict[date, str], day: date) -> str | None:
    if day in holidays:
        return holidays[day]
    if WEEKDAYS[day.weekday()] in settings.weekly_off_days:
        return "Weekly off"
    return None


# ------------------------------------------------------------------ students: marking


def _eligible(session: Session, class_id: uuid.UUID, day: date) -> list[Student]:
    """Students on the class roll that day (joined already, not yet left) (ATT-07)."""
    return list(
        session.scalars(
            select(Student)
            .where(
                Student.class_id == class_id,
                Student.deleted_at.is_(None),
                Student.status.in_([StudentStatus.ACTIVE, StudentStatus.LEFT]),
                Student.join_date <= day,
                (Student.leave_date.is_(None)) | (Student.leave_date >= day),
            )
            .order_by(Student.roll_no, Student.full_name)
        )
    )


def _check_class_access(session: Session, user: CurrentUser, class_id: uuid.UUID) -> None:
    academics_service.get_class(session, class_id)
    if user.role is Role.TEACHER and not academics_service.is_teacher_of_class(
        session, user.id, class_id
    ):
        raise Forbidden("You can only mark attendance for your classes.", code="NOT_YOUR_CLASS")


def can_edit_date(user: CurrentUser, settings: SchoolSettingsData, day: date) -> bool:
    today = clock.today_ist()
    if day > today:
        return False
    if user.role is Role.HEADMASTER:
        return True
    return day >= today - timedelta(days=settings.student_attendance_edit_days)


@dataclass
class RosterEntry:
    student: Student
    status: AttendanceStatus | None


@dataclass
class Roster:
    class_id: uuid.UUID
    day: date
    off_reason: str | None
    editable: bool
    entries: list[RosterEntry]


def roster(session: Session, user: CurrentUser, class_id: uuid.UUID, day: date) -> Roster:
    _check_class_access(session, user, class_id)
    settings = schools_service.get_settings(session)
    students = _eligible(session, class_id, day)
    existing = {
        a.student_id: a.status
        for a in session.scalars(
            select(StudentAttendance).where(
                StudentAttendance.date == day,
                StudentAttendance.student_id.in_([s.id for s in students]),
            )
        )
    }
    return Roster(
        class_id=class_id,
        day=day,
        off_reason=off_reason(settings, holidays_between(session, day, day), day),
        editable=can_edit_date(user, settings, day),
        entries=[RosterEntry(s, existing.get(s.id)) for s in students],
    )


@dataclass
class ClassToday:
    school_class: SchoolClass
    students: int
    marked: int


def classes_today(session: Session, user: CurrentUser) -> tuple[str | None, list[ClassToday]]:
    """Home screen: each of my classes (HM: all) with how many students are marked today."""
    today = clock.today_ist()
    only = (
        academics_service.teacher_class_ids(session, user.id) if user.role is Role.TEACHER else None
    )
    classes = academics_service.list_classes(session, session_id=None, only_ids=only)
    ids = [c.id for c in classes]
    on_roll = academics_service.count_students_by_class(session, ids)
    marked = {
        class_id: int(n)
        for class_id, n in session.execute(
            select(StudentAttendance.class_id, func.count())
            .where(StudentAttendance.date == today, StudentAttendance.class_id.in_(ids))
            .group_by(StudentAttendance.class_id)
        ).tuples()
    }
    reason = off_reason(
        schools_service.get_settings(session), holidays_between(session, today, today), today
    )
    return reason, [ClassToday(c, on_roll.get(c.id, 0), marked.get(c.id, 0)) for c in classes]


@dataclass
class BulkResult:
    created: int = 0
    changed: int = 0
    unchanged: int = 0


def save_bulk(
    session: Session,
    user: CurrentUser,
    class_id: uuid.UUID,
    day: date,
    entries: list[tuple[uuid.UUID, AttendanceStatus]],
    *,
    override_off_day: bool,
) -> BulkResult:
    _check_class_access(session, user, class_id)
    # Two people saving the same register at once would race on (student, date):
    # serialise saves per class for the rest of this transaction.
    session.execute(select(SchoolClass.id).where(SchoolClass.id == class_id).with_for_update())
    settings = schools_service.get_settings(session)
    today = clock.today_ist()
    if day > today:
        raise ValidationFailed("Attendance can't be marked for a future date.", code="FUTURE_DATE")
    if not can_edit_date(user, settings, day):
        raise Forbidden(
            "The edit window for this date has closed. Ask the headmaster.",
            code="EDIT_WINDOW_CLOSED",
        )
    reason = off_reason(settings, holidays_between(session, day, day), day)
    if reason and not (override_off_day and user.role is Role.HEADMASTER):
        raise ValidationFailed(
            f"{day.strftime('%d %b %Y')} is a holiday ({reason}).",
            code="HOLIDAY",
            details={"reason": reason},
        )
    eligible = {s.id for s in _eligible(session, class_id, day)}
    unknown = [str(sid) for sid, _ in entries if sid not in eligible]
    if unknown:
        raise ValidationFailed(
            "Some students aren't in this class on that date.",
            code="STUDENT_NOT_IN_CLASS",
            details={"student_ids": unknown},
        )
    existing = {
        a.student_id: a
        for a in session.scalars(
            select(StudentAttendance).where(
                StudentAttendance.date == day,
                StudentAttendance.student_id.in_([sid for sid, _ in entries]),
            )
        )
    }
    now = clock.utcnow()
    result = BulkResult()
    school_id = current_tenant(session)
    for student_id, status in dict(entries).items():
        row = existing.get(student_id)
        if row is None:
            session.add(
                StudentAttendance(
                    school_id=school_id,
                    student_id=student_id,
                    class_id=class_id,
                    date=day,
                    status=status,
                    marked_by=user.id,
                    marked_at=now,
                )
            )
            result.created += 1
        elif row.status != status:
            audit.record(
                session,
                school_id=school_id,
                actor=user.actor,
                action="UPDATE",
                entity_type="student_attendance",
                entity_id=row.id,
                before={"status": row.status.value, "date": day.isoformat()},
                after={"status": status.value, "student_id": str(student_id)},
            )
            row.status = status
            row.edited_by = user.id
            row.edited_at = now
            result.changed += 1
        else:
            result.unchanged += 1
    if result.created:
        audit.record(
            session,
            school_id=school_id,
            actor=user.actor,
            action="MARK",
            entity_type="student_attendance",
            entity_id=class_id,
            after={"date": day.isoformat(), "created": result.created},
        )
    try:
        session.commit()
    except IntegrityError as exc:  # two people saving the same class at the same moment
        session.rollback()
        raise Conflict(
            "Someone else just saved this class. Reload and try again.", code="CONCURRENT_SAVE"
        ) from exc
    return result


# ------------------------------------------------------------------ students: reports


@dataclass
class DayCell:
    day: date
    status: AttendanceStatus | None
    off: str | None
    in_range: bool


@dataclass
class MonthSummary:
    working_days: int = 0
    present: int = 0
    absent: int = 0
    leave: int = 0
    half_day: int = 0
    not_marked: int = 0

    @property
    def attended(self) -> float:
        return self.present + 0.5 * self.half_day

    @property
    def percentage(self) -> float | None:
        if self.working_days == 0:
            return None
        return round(100 * self.attended / self.working_days, 1)


@dataclass
class StudentMonth:
    student: Student
    month: date
    days: list[DayCell] = field(default_factory=list)
    summary: MonthSummary = field(default_factory=MonthSummary)


def _tally(summary: MonthSummary, status: AttendanceStatus | None) -> None:
    if status is AttendanceStatus.PRESENT:
        summary.present += 1
    elif status is AttendanceStatus.ABSENT:
        summary.absent += 1
    elif status is AttendanceStatus.LEAVE:
        summary.leave += 1
    elif status is AttendanceStatus.HALF_DAY:
        summary.half_day += 1
    else:
        summary.not_marked += 1


def student_month(session: Session, student: Student, month: date) -> StudentMonth:
    return students_months(session, [student], month)[0]


def students_months(session: Session, students: list[Student], month: date) -> list[StudentMonth]:
    """Working days = days in the month (until today) on which the student was enrolled,
    minus holidays/weekly offs, plus off days the HM explicitly marked (ATT-05).
    One query for all students' marks (class register export)."""
    settings = schools_service.get_settings(session)
    start, end = month_bounds(month)
    holidays = holidays_between(session, start, end)
    marks: dict[uuid.UUID, dict[date, AttendanceStatus]] = {s.id: {} for s in students}
    if students:
        for student_id, day, status in session.execute(
            select(
                StudentAttendance.student_id, StudentAttendance.date, StudentAttendance.status
            ).where(
                StudentAttendance.student_id.in_(list(marks)),
                StudentAttendance.date >= start,
                StudentAttendance.date <= end,
            )
        ):
            marks[student_id][day] = status
    today = clock.today_ist()
    offs: dict[date, str | None] = {}
    day = start
    while day <= end:
        offs[day] = off_reason(settings, holidays, day)
        day += timedelta(days=1)
    results: list[StudentMonth] = []
    for student in students:
        result = StudentMonth(student=student, month=month)
        own = marks[student.id]
        for day, off in offs.items():
            enrolled = student.join_date <= day and (
                student.leave_date is None or day <= student.leave_date
            )
            in_range = enrolled and day <= today
            status = own.get(day)
            result.days.append(DayCell(day, status if in_range else None, off, in_range))
            if in_range and (off is None or status is not None):
                result.summary.working_days += 1
                _tally(result.summary, status)
        results.append(result)
    return results


def report_context(session: Session, data: StudentMonth) -> dict[str, object]:
    settings = schools_service.get_settings(session)
    cls = academics_service.get_class(session, data.student.class_id)
    first_weekday = data.month.weekday()
    letters = {
        AttendanceStatus.PRESENT: "P",
        AttendanceStatus.ABSENT: "A",
        AttendanceStatus.LEAVE: "L",
        AttendanceStatus.HALF_DAY: "½",
    }
    cells = [{"blank": True}] * first_weekday + [
        {
            "blank": False,
            "day": c.day.day,
            "mark": letters.get(c.status, "")
            if c.status
            else ("H" if c.off and c.in_range else ""),
            "cls": (c.status.value.lower() if c.status else ("off" if c.off else "")),
        }
        for c in data.days
    ]
    s = data.summary
    return {
        "school_name": settings.name,
        "student_name": data.student.full_name,
        "father_name": data.student.father_name,
        "class_label": cls.label,
        "roll_no": data.student.roll_no,
        "month_label": data.month.strftime("%B %Y"),
        "weeks": [cells[i : i + 7] for i in range(0, len(cells), 7)],
        "summary": s,
        "percentage": "—" if s.percentage is None else f"{s.percentage}%",
        "generated_on": clock.today_ist().strftime("%d %b %Y"),
    }


# ------------------------------------------------------------------ teachers


def today_record(session: Session, teacher_id: uuid.UUID) -> TeacherAttendance | None:
    return session.scalar(
        select(TeacherAttendance).where(
            TeacherAttendance.teacher_user_id == teacher_id,
            TeacherAttendance.date == clock.today_ist(),
        )
    )


def check_in(session: Session, user: CurrentUser) -> tuple[TeacherAttendance, bool]:
    """Today (server time, IST) only; the client can't choose the date (TAT-01/02).
    A second tap returns the existing record."""
    existing = today_record(session, user.id)
    if existing is not None:
        return existing, False
    now = clock.utcnow()
    row = TeacherAttendance(
        school_id=current_tenant(session),
        teacher_user_id=user.id,
        date=clock.today_ist(),
        status=AttendanceStatus.PRESENT,
        check_in_at=now,
        source=TeacherSource.SELF,
        marked_by=user.id,
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()  # double tap racing itself
        again = today_record(session, user.id)
        if again is None:
            raise
        return again, False
    return row, True


def set_own_note(
    session: Session, user: CurrentUser, day: date, note: str | None
) -> TeacherAttendance:
    settings = schools_service.get_settings(session)
    today = clock.today_ist()
    if day > today or day < today - timedelta(days=settings.teacher_attendance_edit_days):
        raise Forbidden(
            "You can only add a note within the allowed days.", code="EDIT_WINDOW_CLOSED"
        )
    row = session.scalar(
        select(TeacherAttendance).where(
            TeacherAttendance.teacher_user_id == user.id, TeacherAttendance.date == day
        )
    )
    if row is None:
        raise NotFound("Mark yourself present first.", code="NOT_CHECKED_IN")
    row.note = (note or "").strip()[:300] or None
    session.commit()
    return row


def hm_set_day(
    session: Session,
    actor: Actor,
    teacher_id: uuid.UUID,
    day: date,
    status: AttendanceStatus,
    note: str | None,
) -> TeacherAttendance:
    teacher = session.scalar(
        select(User).where(
            User.id == teacher_id, User.role == Role.TEACHER, User.deleted_at.is_(None)
        )
    )
    if teacher is None:
        raise NotFound("Teacher not found.")
    row = session.scalar(
        select(TeacherAttendance).where(
            TeacherAttendance.teacher_user_id == teacher_id, TeacherAttendance.date == day
        )
    )
    before = (
        {"status": row.status.value, "source": row.source.value, "note": row.note} if row else None
    )
    now = clock.utcnow()
    if row is None:
        row = TeacherAttendance(
            school_id=current_tenant(session),
            teacher_user_id=teacher_id,
            date=day,
            status=status,
            source=TeacherSource.HEADMASTER,
            marked_by=actor.user_id or teacher_id,
            note=note,
        )
        session.add(row)
    else:
        row.status = status
        row.source = TeacherSource.HEADMASTER
        row.edited_by = actor.user_id
        row.edited_at = now
        if note is not None:
            row.note = note
    session.flush()
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="UPDATE" if before else "CREATE",
        entity_type="teacher_attendance",
        entity_id=row.id,
        before=before,
        after={
            "status": status.value,
            "source": "HEADMASTER",
            "date": day.isoformat(),
            "note": row.note,
        },
    )
    session.commit()
    return row


@dataclass
class TeacherMonth:
    teacher_id: uuid.UUID
    teacher_name: str
    days: list[tuple[date, TeacherAttendance | None, str | None]] = field(default_factory=list)
    summary: MonthSummary = field(default_factory=MonthSummary)


def teacher_months(session: Session, teachers: list[User], month: date) -> list[TeacherMonth]:
    """Days with no record count as 'not marked', never auto-ABSENT (D-030, TAT-04)."""
    settings = schools_service.get_settings(session)
    start, end = month_bounds(month)
    holidays = holidays_between(session, start, end)
    records: dict[tuple[uuid.UUID, date], TeacherAttendance] = {
        (r.teacher_user_id, r.date): r
        for r in session.scalars(
            select(TeacherAttendance).where(
                TeacherAttendance.teacher_user_id.in_([t.id for t in teachers]),
                TeacherAttendance.date >= start,
                TeacherAttendance.date <= end,
            )
        )
    }
    today = clock.today_ist()
    out: list[TeacherMonth] = []
    for teacher in teachers:
        tm = TeacherMonth(teacher.id, teacher.full_name)
        day = start
        while day <= end:
            off = off_reason(settings, holidays, day)
            record = records.get((teacher.id, day))
            tm.days.append((day, record, off))
            if day <= today and (off is None or record is not None):
                tm.summary.working_days += 1
                _tally(tm.summary, record.status if record else None)
            day += timedelta(days=1)
        out.append(tm)
    return out


# ------------------------------------------------------------------ holidays


def list_holidays(session: Session, year: int) -> list[Holiday]:
    return list(
        session.scalars(
            select(Holiday)
            .where(Holiday.date >= date(year, 1, 1), Holiday.date <= date(year, 12, 31))
            .order_by(Holiday.date)
        )
    )


def create_holiday(session: Session, actor: Actor, day: date, name: str) -> Holiday:
    row = Holiday(
        school_id=current_tenant(session), date=day, name=name.strip(), created_by=actor.user_id
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("There is already a holiday on that date.", code="HOLIDAY_EXISTS") from exc
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="CREATE",
        entity_type="holiday",
        entity_id=row.id,
        after={"date": day.isoformat(), "name": row.name},
    )
    session.commit()
    return row


def delete_holiday(session: Session, actor: Actor, holiday_id: uuid.UUID) -> None:
    row = session.scalar(select(Holiday).where(Holiday.id == holiday_id))
    if row is None:
        raise NotFound("Holiday not found.")
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="DELETE",
        entity_type="holiday",
        entity_id=row.id,
        before={"date": row.date.isoformat(), "name": row.name},
    )
    session.delete(row)
    session.commit()


# ------------------------------------------------------------------ monthly notification job


def notify_month_reports(session: Session, month: date) -> int:
    """'Your attendance report for <month> is ready' to every family, once per month (ATT-06)."""
    marker = session.execute(
        pg_insert(JobRun)
        .values(
            id=uuid.uuid4(),
            school_id=current_tenant(session),
            job="monthly-attendance-notify",
            run_key=month.strftime("%Y-%m"),
        )
        .on_conflict_do_nothing(index_elements=["school_id", "job", "run_key"])
        .returning(JobRun.id)
    ).scalar()
    if marker is None:
        session.rollback()
        return 0  # already sent for this month
    start, end = month_bounds(month)
    students = list(
        session.scalars(
            select(Student).where(
                Student.deleted_at.is_(None),
                Student.status.in_([StudentStatus.ACTIVE, StudentStatus.LEFT]),
                Student.join_date <= end,
                (Student.leave_date.is_(None)) | (Student.leave_date >= start),
            )
        )
    )
    links = students_service.linked_user_ids(session, [s.id for s in students])
    names_by_user: dict[uuid.UUID, list[str]] = {}
    for student in students:
        for user_id in links.get(student.id, []):
            names_by_user.setdefault(user_id, []).append(student.full_name)
    label = month.strftime("%B %Y")
    for user_id, names in names_by_user.items():
        notifications_service.notify(
            session,
            [user_id],
            type="ATTENDANCE_REPORT",
            title=f"Attendance report for {label} is ready",
            body=", ".join(sorted(names)),
            deep_link=f"/attendance?month={month.strftime('%Y-%m')}",
        )
    session.commit()
    return len(names_by_user)

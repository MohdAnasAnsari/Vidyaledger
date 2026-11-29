"""Student records and lifecycle (brief §8.1, §8.2). Other modules use the query helpers
(`get_student`, `ensure_can_view`, `subjects_by_student_in_month`, ...)."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core import audit, clock
from app.core.audit import Actor
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams
from app.core.search import ESCAPE, contains_pattern
from app.core.tenancy import current_tenant
from app.modules.academics import service as academics_service
from app.modules.academics.models import SchoolClass, Subject
from app.modules.schools import service as schools_service
from app.modules.students.models import (
    Student,
    StudentSource,
    StudentStatus,
    StudentSubject,
    StudentUserLink,
)
from app.modules.students.permissions import editable_fields
from app.modules.students.schemas import StudentFields, StudentPatch
from app.modules.users import service as users_service
from app.modules.users.deps import CurrentUser
from app.modules.users.models import Role, User
from app.modules.users.schemas import LinkedStudent

_AUDIT_FIELDS = (
    "full_name",
    "father_name",
    "student_phone",
    "father_phone",
    "address",
    "dob",
    "roll_no",
    "class_id",
    "join_date",
    "leave_date",
    "status",
)


@dataclass(frozen=True, slots=True)
class CreatedStudent:
    student: Student
    login_phone: str | None
    one_time_pin: str | None
    login_existing: bool


# ------------------------------------------------------------------ lookups


def get_student(session: Session, student_id: uuid.UUID) -> Student:
    student = session.scalar(
        select(Student).where(Student.id == student_id, Student.deleted_at.is_(None))
    )
    if student is None:
        raise NotFound("Student not found.")
    return student


def is_linked(session: Session, user_id: uuid.UUID, student_id: uuid.UUID) -> bool:
    return (
        session.scalar(
            select(StudentUserLink.id).where(
                StudentUserLink.user_id == user_id, StudentUserLink.student_id == student_id
            )
        )
        is not None
    )


def ensure_can_view(session: Session, user: CurrentUser, student_id: uuid.UUID) -> Student:
    """Staff: any student of the school. Student logins: only linked children; anything else
    is 404 so existence isn't leaked (brief §6)."""
    student = get_student(session, student_id)
    if user.role is Role.STUDENT and not is_linked(session, user.id, student_id):
        raise NotFound("Student not found.")
    return student


def linked_students(session: Session, user_id: uuid.UUID) -> list[LinkedStudent]:
    rows = session.execute(
        select(Student, SchoolClass)
        .join(StudentUserLink, StudentUserLink.student_id == Student.id)
        .join(SchoolClass, SchoolClass.id == Student.class_id)
        .where(StudentUserLink.user_id == user_id, Student.deleted_at.is_(None))
        .order_by(Student.full_name)
    ).tuples()
    return [
        LinkedStudent(id=s.id, full_name=s.full_name, class_label=c.label, roll_no=s.roll_no)
        for s, c in rows
    ]


def linked_user_ids(
    session: Session, student_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[uuid.UUID]]:
    """student_id -> login user ids (for notifications)."""
    out: dict[uuid.UUID, list[uuid.UUID]] = {sid: [] for sid in student_ids}
    if not student_ids:
        return out
    for student_id, user_id in session.execute(
        select(StudentUserLink.student_id, StudentUserLink.user_id).where(
            StudentUserLink.student_id.in_(student_ids)
        )
    ).tuples():
        out[student_id].append(user_id)
    return out


def _login_for_phone(session: Session, phone: str) -> User | None:
    return session.scalar(
        select(User).where(
            User.phone == phone, User.role == Role.STUDENT, User.deleted_at.is_(None)
        )
    )


# ------------------------------------------------------------------ subjects over time


def subjects_by_student_in_month(
    session: Session, student_ids: list[uuid.UUID], month: date
) -> dict[uuid.UUID, set[uuid.UUID]]:
    out: dict[uuid.UUID, set[uuid.UUID]] = {sid: set() for sid in student_ids}
    if not student_ids:
        return out
    rows = session.execute(
        select(StudentSubject.student_id, StudentSubject.subject_id).where(
            StudentSubject.student_id.in_(student_ids),
            StudentSubject.from_month <= month,
            or_(StudentSubject.to_month.is_(None), StudentSubject.to_month >= month),
        )
    ).tuples()
    for student_id, subject_id in rows:
        out[student_id].add(subject_id)
    return out


def current_subjects(session: Session, student_id: uuid.UUID) -> list[Subject]:
    """Subjects open now or starting later (what the student is enrolled in going forward)."""
    month = clock.month_start(clock.today_ist())
    ids = set(
        session.scalars(
            select(StudentSubject.subject_id).where(
                StudentSubject.student_id == student_id,
                or_(StudentSubject.to_month.is_(None), StudentSubject.to_month >= month),
            )
        )
    )
    return sorted(academics_service.get_subjects(session, ids), key=lambda s: s.name)


def _check_subjects_offered(
    session: Session, class_id: uuid.UUID, subject_ids: list[uuid.UUID]
) -> None:
    offered = academics_service.class_subject_ids(session, class_id)
    missing = set(subject_ids) - offered
    if missing:
        raise ValidationFailed(
            "Some subjects aren't offered in this class.",
            code="SUBJECT_NOT_IN_CLASS",
            details={"subject_ids": sorted(str(s) for s in missing)},
        )


def _open_subjects(
    session: Session, student: Student, subject_ids: list[uuid.UUID], from_month: date, actor: Actor
) -> None:
    for subject_id in dict.fromkeys(subject_ids):
        session.add(
            StudentSubject(
                school_id=student.school_id,
                student_id=student.id,
                subject_id=subject_id,
                from_month=from_month,
                created_by=actor.user_id,
            )
        )


# ------------------------------------------------------------------ create / approve


def _next_roll_no(session: Session, class_id: uuid.UUID, session_id: uuid.UUID) -> int:
    current = session.scalar(
        select(func.max(Student.roll_no)).where(
            Student.class_id == class_id,
            Student.session_id == session_id,
            Student.deleted_at.is_(None),
        )
    )
    return (current or 0) + 1


def _link(session: Session, student: Student, user: User) -> None:
    if not is_linked(session, user.id, student.id):
        session.add(
            StudentUserLink(school_id=student.school_id, user_id=user.id, student_id=student.id)
        )


def _activate_login(session: Session, actor: Actor, student: Student) -> tuple[str | None, bool]:
    """Ensure the family login for father_phone exists and is linked. Returns (pin, existed)."""
    user, pin = users_service.ensure_student_login(
        session, actor, phone=student.father_phone, full_name=student.father_name
    )
    _link(session, student, user)
    return pin, pin is None


def create_student(
    session: Session,
    actor: Actor,
    data: StudentFields,
    *,
    source: StudentSource,
    consent_at: datetime | None,
    activate: bool = True,
) -> CreatedStudent:
    """Shared by in-app 'Add student' and intake approval. Caller commits."""
    if consent_at is None:
        raise ValidationFailed(
            "Parent consent (DPDP Act 2023) is required.", code="CONSENT_REQUIRED"
        )
    current = schools_service.current_session(session)
    cls = academics_service.get_class(session, data.class_id)
    if cls.session_id != current.id:
        raise ValidationFailed("The class isn't in the current session.", code="CLASS_NOT_CURRENT")
    _check_subjects_offered(session, cls.id, data.subject_ids)
    now = clock.utcnow()

    student: Student | None = None
    for _attempt in range(3):
        roll_no = data.roll_no
        if roll_no is None and activate:
            roll_no = _next_roll_no(session, cls.id, current.id)
        candidate = Student(
            school_id=current_tenant(session),
            session_id=current.id,
            class_id=cls.id,
            roll_no=roll_no,
            full_name=data.full_name,
            father_name=data.father_name,
            student_phone=data.student_phone,
            father_phone=data.father_phone,
            address=data.address,
            dob=data.dob,
            join_date=data.join_date,
            status=StudentStatus.ACTIVE if activate else StudentStatus.PENDING,
            source=source,
            consent_given_at=consent_at,
            created_by=actor.user_id,
            approved_by=actor.user_id if activate else None,
            approved_at=now if activate else None,
        )
        try:
            with session.begin_nested():
                session.add(candidate)
                session.flush()
        except IntegrityError as exc:
            if data.roll_no is not None:
                raise Conflict(
                    "This roll number is already used in the class.", code="ROLL_NO_TAKEN"
                ) from exc
            continue  # another approval took the same auto number: pick the next one
        student = candidate
        break
    if student is None:
        raise Conflict("Could not assign a roll number; try again.", code="ROLL_NO_TAKEN")

    _open_subjects(session, student, data.subject_ids, clock.month_start(data.join_date), actor)
    pin: str | None = None
    existed = False
    if activate:
        pin, existed = _activate_login(session, actor, student)
    session.flush()
    audit.record(
        session,
        school_id=student.school_id,
        actor=actor,
        action="CREATE",
        entity_type="student",
        entity_id=student.id,
        after={
            **audit.snapshot(student, *_AUDIT_FIELDS),
            "source": source.value,
            "subject_ids": sorted(str(s) for s in data.subject_ids),
        },
    )
    return CreatedStudent(
        student=student,
        login_phone=student.father_phone if activate else None,
        one_time_pin=pin,
        login_existing=existed,
    )


def add_student(
    session: Session, actor: Actor, data: StudentFields, *, consent_confirmed: bool, activate: bool
) -> CreatedStudent:
    created = create_student(
        session,
        actor,
        data,
        source=StudentSource.APP,
        consent_at=clock.utcnow() if consent_confirmed else None,
        activate=activate,
    )
    session.commit()
    return created


def activate_student(session: Session, user: CurrentUser, student_id: uuid.UUID) -> CreatedStudent:
    student = get_student(session, student_id)
    if student.status is not StudentStatus.PENDING:
        raise Conflict("Only draft students can be activated.", code="NOT_PENDING")
    if not user.is_headmaster and student.created_by != user.id:
        raise Forbidden()
    if student.roll_no is None:
        student.roll_no = _next_roll_no(session, student.class_id, student.session_id)
    student.status = StudentStatus.ACTIVE
    student.approved_by = user.id
    student.approved_at = clock.utcnow()
    student.updated_by = user.id
    pin, existed = _activate_login(session, user.actor, student)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict(
            "This roll number is already used in the class.", code="ROLL_NO_TAKEN"
        ) from exc
    audit.record(
        session,
        school_id=student.school_id,
        actor=user.actor,
        action="ACTIVATE",
        entity_type="student",
        entity_id=student.id,
        before={"status": "PENDING"},
        after={"status": "ACTIVE", "roll_no": student.roll_no},
    )
    session.commit()
    return CreatedStudent(student, student.father_phone, pin, existed)


# ------------------------------------------------------------------ update / lifecycle


def update_student(
    session: Session, user: CurrentUser, student_id: uuid.UUID, patch: StudentPatch
) -> tuple[Student, str | None]:
    """Returns (student, one-time PIN if a father_phone change created a new login)."""
    student = get_student(session, student_id)
    changes = patch.model_dump(exclude_unset=True)
    allowed = editable_fields(user, student)
    blocked = sorted(set(changes) - allowed)
    if blocked:
        raise Forbidden(
            "You can't change these fields.", code="FIELD_NOT_EDITABLE", details={"fields": blocked}
        )
    if not changes:
        return student, None
    before = audit.snapshot(student, *_AUDIT_FIELDS)
    old_phone = student.father_phone
    if "class_id" in changes and changes["class_id"] != student.class_id:
        cls = academics_service.get_class(session, changes["class_id"])
        if cls.session_id != student.session_id:
            raise ValidationFailed(
                "The class isn't in the student's session.", code="CLASS_NOT_CURRENT"
            )
        # Class change applies from next month for fees (dues already generated never change);
        # subjects not offered in the new class are dropped from next month.
        offered = academics_service.class_subject_ids(session, cls.id)
        keep = [s.id for s in current_subjects(session, student.id) if s.id in offered]
        _change_subjects(session, user.actor, student, keep, audit_it=False)
        if student.roll_no is not None and "roll_no" not in changes:
            changes["roll_no"] = _next_roll_no(session, cls.id, student.session_id)
    for key, value in changes.items():
        setattr(student, key, value)
    if student.leave_date and student.leave_date < student.join_date:
        raise ValidationFailed("Leaving date can't be before joining date.", code="DATES_INVALID")
    student.updated_by = user.id
    pin: str | None = None
    if student.father_phone != old_phone and student.status is StudentStatus.ACTIVE:
        old_login = _login_for_phone(session, old_phone)
        if old_login is not None:
            session.execute(
                delete(StudentUserLink).where(
                    StudentUserLink.user_id == old_login.id,
                    StudentUserLink.student_id == student.id,
                )
            )
        pin, _ = _activate_login(session, user.actor, student)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict(
            "This roll number is already used in the class.", code="ROLL_NO_TAKEN"
        ) from exc
    diff = audit.changed_fields(before, audit.snapshot(student, *_AUDIT_FIELDS))
    if diff["after"]:
        audit.record(
            session,
            school_id=student.school_id,
            actor=user.actor,
            action="UPDATE",
            entity_type="student",
            entity_id=student.id,
            before=diff["before"],
            after=diff["after"],
        )
    session.commit()
    return student, pin


def _effective_change_month(student: Student) -> date:
    """Subject/class changes apply from next month (brief §8.2), or from the join month if the
    student hasn't started yet."""
    next_month = clock.add_months(clock.month_start(clock.today_ist()), 1)
    return max(next_month, clock.month_start(student.join_date))


def _change_subjects(
    session: Session,
    actor: Actor,
    student: Student,
    subject_ids: list[uuid.UUID],
    *,
    audit_it: bool,
) -> date:
    effective = _effective_change_month(student)
    last_month = clock.add_months(effective, -1)
    wanted = set(subject_ids)
    open_rows = list(
        session.scalars(
            select(StudentSubject).where(
                StudentSubject.student_id == student.id, StudentSubject.to_month.is_(None)
            )
        )
    )
    before = {r.subject_id for r in open_rows}
    for row in open_rows:
        if row.subject_id in wanted:
            continue
        if row.from_month >= effective:
            session.delete(row)
        else:
            row.to_month = last_month
            row.updated_by = actor.user_id
    _open_subjects(session, student, sorted(wanted - before), effective, actor)
    if audit_it and wanted != before:
        audit.record(
            session,
            school_id=student.school_id,
            actor=actor,
            action="UPDATE",
            entity_type="student_subjects",
            entity_id=student.id,
            before={"subject_ids": sorted(str(s) for s in before)},
            after={
                "subject_ids": sorted(str(s) for s in wanted),
                "effective_month": effective.isoformat(),
            },
        )
    return effective


def change_subjects(
    session: Session, actor: Actor, student_id: uuid.UUID, subject_ids: list[uuid.UUID]
) -> date:
    student = get_student(session, student_id)
    if student.status is StudentStatus.LEFT:
        raise Conflict("The student has left.", code="STUDENT_LEFT")
    _check_subjects_offered(session, student.class_id, subject_ids)
    effective = _change_subjects(session, actor, student, subject_ids, audit_it=True)
    session.commit()
    return effective


def mark_left(session: Session, actor: Actor, student_id: uuid.UUID, leave_date: date) -> Student:
    student = get_student(session, student_id)
    if student.status is StudentStatus.LEFT:
        raise Conflict("The student has already left.", code="STUDENT_LEFT")
    if leave_date < student.join_date:
        raise ValidationFailed("Leaving date can't be before joining date.", code="DATES_INVALID")
    leave_month = clock.month_start(leave_date)
    for row in session.scalars(
        select(StudentSubject).where(
            StudentSubject.student_id == student.id, StudentSubject.to_month.is_(None)
        )
    ):
        if row.from_month > leave_month:
            session.delete(row)
        else:
            row.to_month = leave_month
    before = {"status": student.status.value, "leave_date": None}
    student.status = StudentStatus.LEFT
    student.leave_date = leave_date
    student.updated_by = actor.user_id
    audit.record(
        session,
        school_id=student.school_id,
        actor=actor,
        action="UPDATE",
        entity_type="student",
        entity_id=student.id,
        before=before,
        after={"status": "LEFT", "leave_date": leave_date.isoformat()},
    )
    session.commit()
    return student


def reset_pin(session: Session, actor: Actor, student_id: uuid.UUID) -> tuple[str, str, int]:
    """New one-time PIN for the family login. Returns (phone, pin, linked student count)."""
    student = get_student(session, student_id)
    login = _login_for_phone(session, student.father_phone)
    if login is None or not is_linked(session, login.id, student.id):
        raise Conflict("This student has no login yet.", code="NO_LOGIN")
    pin = users_service.reset_student_pin(session, actor, login)
    count = session.scalar(
        select(func.count()).select_from(StudentUserLink).where(StudentUserLink.user_id == login.id)
    )
    session.commit()
    return login.phone, pin, int(count or 0)


# ------------------------------------------------------------------ listing


def _list_query(
    *,
    session_id: uuid.UUID,
    class_id: uuid.UUID | None,
    status: StudentStatus | None,
    search: str | None,
    added_by: uuid.UUID | None,
) -> Select[tuple[Student, SchoolClass, str]]:
    creator = aliased(User)
    stmt = (
        select(Student, SchoolClass, creator.full_name)
        .join(SchoolClass, SchoolClass.id == Student.class_id)
        .outerjoin(creator, creator.id == Student.created_by)
        .where(Student.session_id == session_id, Student.deleted_at.is_(None))
    )
    if class_id:
        stmt = stmt.where(Student.class_id == class_id)
    if status:
        stmt = stmt.where(Student.status == status)
    if added_by:
        stmt = stmt.where(Student.created_by == added_by)
    if search:
        like = contains_pattern(search)
        stmt = stmt.where(
            or_(
                Student.full_name.ilike(like, escape=ESCAPE),
                Student.father_name.ilike(like, escape=ESCAPE),
                Student.father_phone.like(like, escape=ESCAPE),
                Student.student_phone.like(like, escape=ESCAPE),
            )
        )
    return stmt.order_by(
        SchoolClass.display_order, SchoolClass.name, Student.roll_no, Student.full_name
    )


def list_students(
    session: Session,
    params: PageParams,
    *,
    class_id: uuid.UUID | None = None,
    status: StudentStatus | None = None,
    search: str | None = None,
    added_by: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
) -> tuple[list[tuple[Student, SchoolClass, str]], int]:
    sid = session_id or schools_service.current_session(session).id
    stmt = _list_query(
        session_id=sid, class_id=class_id, status=status, search=search, added_by=added_by
    )
    total = session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = list(session.execute(stmt.limit(params.limit).offset(params.offset)).tuples())
    return rows, total


def creator_name(session: Session, user_id: uuid.UUID | None) -> str | None:
    if user_id is None:
        return None
    return session.scalar(select(User.full_name).where(User.id == user_id))

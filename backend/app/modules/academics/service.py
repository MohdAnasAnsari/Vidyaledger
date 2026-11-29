"""Classes, subjects and teacher assignments. Other modules call the query helpers at the
bottom (`get_class`, `teacher_class_ids`, `resolve_class_label`, ...)."""

import re
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.audit import Actor
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.tenancy import current_tenant
from app.modules.academics.models import (
    ClassSubject,
    SchoolClass,
    Subject,
    TeacherClassAssignment,
)
from app.modules.academics.schemas import AssignmentIn, ClassIn, ClassPatch, SubjectIn, SubjectPatch
from app.modules.schools import service as schools_service
from app.modules.students.models import Student, StudentStatus
from app.modules.users.models import Role, User

_CLASS_FIELDS = ("name", "section", "display_order", "session_id")
_ROMAN = {
    "I": "1", "II": "2", "III": "3", "IV": "4", "V": "5", "VI": "6",
    "VII": "7", "VIII": "8", "IX": "9", "X": "10", "XI": "11", "XII": "12",
}  # fmt: skip


# ------------------------------------------------------------------ classes


def get_class(session: Session, class_id: uuid.UUID) -> SchoolClass:
    found = session.scalar(
        select(SchoolClass).where(SchoolClass.id == class_id, SchoolClass.deleted_at.is_(None))
    )
    if found is None:
        raise NotFound("Class not found.")
    return found


def list_classes(
    session: Session, *, session_id: uuid.UUID | None, only_ids: set[uuid.UUID] | None = None
) -> list[SchoolClass]:
    sid = session_id or schools_service.current_session(session).id
    stmt = select(SchoolClass).where(
        SchoolClass.session_id == sid, SchoolClass.deleted_at.is_(None)
    )
    if only_ids is not None:
        stmt = stmt.where(SchoolClass.id.in_(only_ids))
    return list(
        session.scalars(
            stmt.order_by(SchoolClass.display_order, SchoolClass.name, SchoolClass.section)
        )
    )


def create_class(session: Session, actor: Actor, data: ClassIn) -> SchoolClass:
    session_id = data.session_id or schools_service.current_session(session).id
    schools_service.get_session_by_id(session, session_id)
    row = SchoolClass(
        school_id=current_tenant(session),
        session_id=session_id,
        name=data.name,
        section=data.section,
        display_order=data.display_order,
        created_by=actor.user_id,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("This class already exists in the session.", code="CLASS_EXISTS") from exc
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="CREATE",
        entity_type="class",
        entity_id=row.id,
        after=audit.snapshot(row, *_CLASS_FIELDS),
    )
    session.commit()
    return row


def update_class(
    session: Session, actor: Actor, class_id: uuid.UUID, data: ClassPatch
) -> SchoolClass:
    row = get_class(session, class_id)
    before = audit.snapshot(row, *_CLASS_FIELDS)
    changes = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(row, key, value)
    row.updated_by = actor.user_id
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("This class already exists in the session.", code="CLASS_EXISTS") from exc
    diff = audit.changed_fields(before, audit.snapshot(row, *_CLASS_FIELDS))
    if diff["after"]:
        audit.record(
            session,
            school_id=row.school_id,
            actor=actor,
            action="UPDATE",
            entity_type="class",
            entity_id=row.id,
            before=diff["before"],
            after=diff["after"],
        )
    session.commit()
    return row


def class_subjects(session: Session, class_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Subject]]:
    out: dict[uuid.UUID, list[Subject]] = {cid: [] for cid in class_ids}
    if not class_ids:
        return out
    rows = session.execute(
        select(ClassSubject.class_id, Subject)
        .join(Subject, Subject.id == ClassSubject.subject_id)
        .where(ClassSubject.class_id.in_(class_ids), Subject.deleted_at.is_(None))
        .order_by(Subject.name)
    ).tuples()
    for class_id, subject in rows:
        out[class_id].append(subject)
    return out


def class_subject_ids(session: Session, class_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        session.scalars(select(ClassSubject.subject_id).where(ClassSubject.class_id == class_id))
    )


def set_class_subjects(
    session: Session, actor: Actor, class_id: uuid.UUID, subject_ids: list[uuid.UUID]
) -> list[Subject]:
    row = get_class(session, class_id)
    wanted = set(subject_ids)
    found = {s.id for s in get_subjects(session, wanted)}
    if found != wanted:
        raise ValidationFailed("Unknown subject.", code="SUBJECT_NOT_FOUND")
    before = class_subject_ids(session, class_id)
    session.execute(
        delete(ClassSubject).where(
            ClassSubject.class_id == class_id, ClassSubject.subject_id.not_in(wanted)
        )
    )
    for subject_id in wanted - before:
        session.add(
            ClassSubject(
                school_id=row.school_id,
                class_id=class_id,
                subject_id=subject_id,
                created_by=actor.user_id,
            )
        )
    if wanted != before:
        audit.record(
            session,
            school_id=row.school_id,
            actor=actor,
            action="UPDATE",
            entity_type="class_subjects",
            entity_id=class_id,
            before={"subject_ids": sorted(str(s) for s in before)},
            after={"subject_ids": sorted(str(s) for s in wanted)},
        )
    session.commit()
    return class_subjects(session, [class_id])[class_id]


# ------------------------------------------------------------------ subjects


def list_subjects(session: Session) -> list[Subject]:
    return list(
        session.scalars(select(Subject).where(Subject.deleted_at.is_(None)).order_by(Subject.name))
    )


def get_subjects(session: Session, subject_ids: set[uuid.UUID]) -> list[Subject]:
    if not subject_ids:
        return []
    return list(
        session.scalars(
            select(Subject).where(Subject.id.in_(subject_ids), Subject.deleted_at.is_(None))
        )
    )


def create_subject(session: Session, actor: Actor, data: SubjectIn) -> Subject:
    row = Subject(
        school_id=current_tenant(session), name=data.name, code=data.code, created_by=actor.user_id
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("A subject with this code exists.", code="SUBJECT_EXISTS") from exc
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="CREATE",
        entity_type="subject",
        entity_id=row.id,
        after=audit.snapshot(row, "name", "code"),
    )
    session.commit()
    return row


def update_subject(
    session: Session, actor: Actor, subject_id: uuid.UUID, data: SubjectPatch
) -> Subject:
    found = get_subjects(session, {subject_id})
    if not found:
        raise NotFound("Subject not found.")
    row = found[0]
    if data.name is not None and data.name != row.name:
        audit.record(
            session,
            school_id=row.school_id,
            actor=actor,
            action="UPDATE",
            entity_type="subject",
            entity_id=row.id,
            before={"name": row.name},
            after={"name": data.name},
        )
        row.name = data.name
        row.updated_by = actor.user_id
    session.commit()
    return row


# ------------------------------------------------------------------ teacher assignments


def _assignment_rows(
    session: Session, *, teacher_id: uuid.UUID | None, class_id: uuid.UUID | None
) -> list[tuple[TeacherClassAssignment, str, str, str | None]]:
    stmt = (
        select(TeacherClassAssignment, User.full_name, SchoolClass, Subject.name)
        .join(User, User.id == TeacherClassAssignment.teacher_user_id)
        .join(SchoolClass, SchoolClass.id == TeacherClassAssignment.class_id)
        .outerjoin(Subject, Subject.id == TeacherClassAssignment.subject_id)
        .where(SchoolClass.deleted_at.is_(None))
    )
    if teacher_id:
        stmt = stmt.where(TeacherClassAssignment.teacher_user_id == teacher_id)
    if class_id:
        stmt = stmt.where(TeacherClassAssignment.class_id == class_id)
    rows = session.execute(stmt.order_by(SchoolClass.display_order, User.full_name)).tuples()
    return [(a, name, cls.label, subject) for a, name, cls, subject in rows]


def list_assignments(
    session: Session, *, teacher_id: uuid.UUID | None = None, class_id: uuid.UUID | None = None
) -> list[tuple[TeacherClassAssignment, str, str, str | None]]:
    return _assignment_rows(session, teacher_id=teacher_id, class_id=class_id)


def create_assignment(session: Session, actor: Actor, data: AssignmentIn) -> TeacherClassAssignment:
    teacher = session.scalar(
        select(User).where(
            User.id == data.teacher_user_id, User.role == Role.TEACHER, User.deleted_at.is_(None)
        )
    )
    if teacher is None:
        raise NotFound("Teacher not found.")
    cls = get_class(session, data.class_id)
    if data.subject_id is not None and data.subject_id not in class_subject_ids(session, cls.id):
        raise ValidationFailed(
            "This subject isn't offered in the class.", code="SUBJECT_NOT_IN_CLASS"
        )
    row = TeacherClassAssignment(
        school_id=cls.school_id,
        teacher_user_id=teacher.id,
        class_id=cls.id,
        subject_id=data.subject_id,
        is_class_teacher=data.is_class_teacher,
        created_by=actor.user_id,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("This assignment already exists.", code="ASSIGNMENT_EXISTS") from exc
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="CREATE",
        entity_type="teacher_assignment",
        entity_id=row.id,
        after=audit.snapshot(row, "teacher_user_id", "class_id", "subject_id", "is_class_teacher"),
    )
    session.commit()
    return row


def _get_assignment(session: Session, assignment_id: uuid.UUID) -> TeacherClassAssignment:
    row = session.scalar(
        select(TeacherClassAssignment).where(TeacherClassAssignment.id == assignment_id)
    )
    if row is None:
        raise NotFound("Assignment not found.")
    return row


def update_assignment(
    session: Session, actor: Actor, assignment_id: uuid.UUID, *, is_class_teacher: bool
) -> TeacherClassAssignment:
    row = _get_assignment(session, assignment_id)
    if row.is_class_teacher != is_class_teacher:
        audit.record(
            session,
            school_id=row.school_id,
            actor=actor,
            action="UPDATE",
            entity_type="teacher_assignment",
            entity_id=row.id,
            before={"is_class_teacher": row.is_class_teacher},
            after={"is_class_teacher": is_class_teacher},
        )
        row.is_class_teacher = is_class_teacher
        row.updated_by = actor.user_id
    session.commit()
    return row


def delete_assignment(session: Session, actor: Actor, assignment_id: uuid.UUID) -> None:
    row = _get_assignment(session, assignment_id)
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="DELETE",
        entity_type="teacher_assignment",
        entity_id=row.id,
        before=audit.snapshot(row, "teacher_user_id", "class_id", "subject_id", "is_class_teacher"),
    )
    session.delete(row)
    session.commit()


# ------------------------------------------------------------------ helpers for other modules


def teacher_class_ids(session: Session, teacher_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        session.scalars(
            select(TeacherClassAssignment.class_id).where(
                TeacherClassAssignment.teacher_user_id == teacher_id
            )
        )
    )


def is_teacher_of_class(session: Session, teacher_id: uuid.UUID, class_id: uuid.UUID) -> bool:
    return class_id in teacher_class_ids(session, teacher_id)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def resolve_class_label(session: Session, session_id: uuid.UUID, label: str) -> SchoolClass | None:
    """Match free text from a form ("Class 6-A", "6a", "VI A", "6") to a class in the session."""
    text = re.sub(r"(?i)^\s*(class|std|standard|grade)\s*", "", label.strip())
    match = re.match(r"^\s*([0-9]+|[IVXivx]+)\s*[-/ ]?\s*([A-Za-z])?\s*$", text)
    if not match:
        return None
    raw_name, raw_section = match.group(1), match.group(2)
    name = _ROMAN.get(raw_name.upper(), raw_name)
    section = raw_section.upper() if raw_section else None
    candidates = [
        c for c in list_classes(session, session_id=session_id) if _norm(c.name) == _norm(name)
    ]
    if section:
        candidates = [c for c in candidates if (c.section or "").upper() == section]
    elif len(candidates) > 1:
        candidates = [c for c in candidates if c.section is None]
    return candidates[0] if len(candidates) == 1 else None


def resolve_subject_names(session: Session, names: list[str]) -> tuple[list[Subject], list[str]]:
    """Map subject names/codes (case-insensitive) to subjects. Returns (found, unknown)."""
    subjects = list_subjects(session)
    by_key: dict[str, Subject] = {}
    for subject in subjects:
        by_key[_norm(subject.name)] = subject
        by_key[_norm(subject.code)] = subject
    found: list[Subject] = []
    unknown: list[str] = []
    for name in names:
        match = by_key.get(_norm(name))
        if match is None:
            unknown.append(name)
        elif match not in found:
            found.append(match)
    return found, unknown


def count_students_by_class(session: Session, class_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not class_ids:
        return {}
    rows = session.execute(
        select(Student.class_id, func.count())
        .where(
            Student.class_id.in_(class_ids),
            Student.status == StudentStatus.ACTIVE,
            Student.deleted_at.is_(None),
        )
        .group_by(Student.class_id)
    ).tuples()
    return {class_id: int(count) for class_id, count in rows}

import uuid

from fastapi import APIRouter, status
from sqlalchemy.orm import Session

from app.core.db import DbSession
from app.modules.academics import service
from app.modules.academics.models import SchoolClass, TeacherClassAssignment
from app.modules.academics.schemas import (
    AssignmentIn,
    AssignmentOut,
    AssignmentPatch,
    ClassIn,
    ClassOut,
    ClassPatch,
    ClassSubjectsIn,
    SubjectBrief,
    SubjectIn,
    SubjectPatch,
)
from app.modules.users.deps import HeadmasterUser, StaffUser

router = APIRouter(tags=["academics"])


def _classes_out(session: Session, classes: list[SchoolClass]) -> list[ClassOut]:
    ids = [c.id for c in classes]
    subjects = service.class_subjects(session, ids)
    counts = service.count_students_by_class(session, ids)
    return [
        ClassOut(
            id=c.id,
            session_id=c.session_id,
            name=c.name,
            section=c.section,
            label=c.label,
            display_order=c.display_order,
            subjects=[SubjectBrief.model_validate(s) for s in subjects.get(c.id, [])],
            student_count=counts.get(c.id, 0),
        )
        for c in classes
    ]


def _assignment_out(
    row: tuple[TeacherClassAssignment, str, str, str | None],
) -> AssignmentOut:
    assignment, teacher_name, class_label, subject_name = row
    return AssignmentOut(
        id=assignment.id,
        teacher_user_id=assignment.teacher_user_id,
        teacher_name=teacher_name,
        class_id=assignment.class_id,
        class_label=class_label,
        subject_id=assignment.subject_id,
        subject_name=subject_name,
        is_class_teacher=assignment.is_class_teacher,
    )


# ------------------------------------------------------------------ classes


@router.get("/classes")
def list_classes(
    user: StaffUser,
    session: DbSession,
    session_id: uuid.UUID | None = None,
    mine: bool = False,
) -> list[ClassOut]:
    """All classes of a session (default: current). `mine=true`: a teacher's assigned classes."""
    only = service.teacher_class_ids(session, user.id) if mine else None
    return _classes_out(
        session, service.list_classes(session, session_id=session_id, only_ids=only)
    )


@router.post("/classes", status_code=status.HTTP_201_CREATED)
def create_class(data: ClassIn, user: HeadmasterUser, session: DbSession) -> ClassOut:
    return _classes_out(session, [service.create_class(session, user.actor, data)])[0]


@router.patch("/classes/{class_id}")
def update_class(
    class_id: uuid.UUID, data: ClassPatch, user: HeadmasterUser, session: DbSession
) -> ClassOut:
    return _classes_out(session, [service.update_class(session, user.actor, class_id, data)])[0]


@router.put("/classes/{class_id}/subjects")
def set_class_subjects(
    class_id: uuid.UUID, data: ClassSubjectsIn, user: HeadmasterUser, session: DbSession
) -> list[SubjectBrief]:
    subjects = service.set_class_subjects(session, user.actor, class_id, data.subject_ids)
    return [SubjectBrief.model_validate(s) for s in subjects]


# ------------------------------------------------------------------ subjects


@router.get("/subjects")
def list_subjects(_: StaffUser, session: DbSession) -> list[SubjectBrief]:
    return [SubjectBrief.model_validate(s) for s in service.list_subjects(session)]


@router.post("/subjects", status_code=status.HTTP_201_CREATED)
def create_subject(data: SubjectIn, user: HeadmasterUser, session: DbSession) -> SubjectBrief:
    return SubjectBrief.model_validate(service.create_subject(session, user.actor, data))


@router.patch("/subjects/{subject_id}")
def update_subject(
    subject_id: uuid.UUID, data: SubjectPatch, user: HeadmasterUser, session: DbSession
) -> SubjectBrief:
    return SubjectBrief.model_validate(
        service.update_subject(session, user.actor, subject_id, data)
    )


# ------------------------------------------------------------------ teacher assignments


@router.get("/teacher-assignments")
def list_assignments(
    user: StaffUser,
    session: DbSession,
    teacher_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
) -> list[AssignmentOut]:
    """HM sees everything; a teacher only sees their own assignments."""
    if not user.is_headmaster:
        teacher_id = user.id
    rows = service.list_assignments(session, teacher_id=teacher_id, class_id=class_id)
    return [_assignment_out(r) for r in rows]


@router.post("/teacher-assignments", status_code=status.HTTP_201_CREATED)
def create_assignment(
    data: AssignmentIn, user: HeadmasterUser, session: DbSession
) -> AssignmentOut:
    row = service.create_assignment(session, user.actor, data)
    return _assignment_out(
        service.list_assignments(session, teacher_id=row.teacher_user_id, class_id=row.class_id)[0]
    )


@router.patch("/teacher-assignments/{assignment_id}")
def update_assignment(
    assignment_id: uuid.UUID, data: AssignmentPatch, user: HeadmasterUser, session: DbSession
) -> AssignmentOut:
    row = service.update_assignment(
        session, user.actor, assignment_id, is_class_teacher=data.is_class_teacher
    )
    rows = service.list_assignments(session, teacher_id=row.teacher_user_id, class_id=row.class_id)
    return _assignment_out(next(r for r in rows if r[0].id == row.id))


@router.delete("/teacher-assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_assignment(assignment_id: uuid.UUID, user: HeadmasterUser, session: DbSession) -> None:
    service.delete_assignment(session, user.actor, assignment_id)

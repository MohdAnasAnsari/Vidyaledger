import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import DbSession
from app.core.errors import Forbidden
from app.core.pagination import Page, Paging
from app.modules.academics import service as academics_service
from app.modules.academics.schemas import SubjectBrief
from app.modules.students import intake, service
from app.modules.students.models import IntakeStatus, IntakeSubmission, Student, StudentStatus
from app.modules.students.schemas import (
    IntakeAccepted,
    IntakeApprove,
    IntakeOut,
    LeaveIn,
    OneTimePinOut,
    RejectIn,
    SelectStudentIn,
    StudentCreate,
    StudentCreatedOut,
    StudentListItem,
    StudentOut,
    StudentPatch,
    SubjectsChange,
)
from app.modules.users.deps import AuthUser, HeadmasterUser, StaffUser, require_feature
from app.modules.users.models import Role
from app.modules.users.schemas import LinkedStudent

router = APIRouter(tags=["students"])
intake_router = APIRouter(
    prefix="/intake", tags=["intake"], dependencies=[Depends(require_feature("google_form_intake"))]
)
webhook_router = APIRouter(prefix="/intake", tags=["intake"])


def student_out(session: Session, student: Student) -> StudentOut:
    cls = academics_service.get_class(session, student.class_id)
    return StudentOut(
        id=student.id,
        session_id=student.session_id,
        class_id=student.class_id,
        class_label=cls.label,
        roll_no=student.roll_no,
        full_name=student.full_name,
        father_name=student.father_name,
        student_phone=student.student_phone,
        father_phone=student.father_phone,
        address=student.address,
        dob=student.dob,
        join_date=student.join_date,
        leave_date=student.leave_date,
        status=student.status,
        source=student.source,
        consent_given_at=student.consent_given_at,
        created_by=student.created_by,
        created_by_name=service.creator_name(session, student.created_by),
        approved_at=student.approved_at,
        subjects=[
            SubjectBrief.model_validate(s) for s in service.current_subjects(session, student.id)
        ],
    )


def _created_out(session: Session, created: service.CreatedStudent) -> StudentCreatedOut:
    return StudentCreatedOut(
        student=student_out(session, created.student),
        login_phone=created.login_phone,
        one_time_pin=created.one_time_pin,
        login_existing=created.login_existing,
    )


# ------------------------------------------------------------------ students


@router.get("/students")
def list_students(
    _: StaffUser,
    session: DbSession,
    paging: Paging,
    class_id: uuid.UUID | None = None,
    status_: Annotated[StudentStatus | None, Query(alias="status")] = None,
    search: Annotated[str | None, Query(max_length=60)] = None,
    added_by: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
) -> Page[StudentListItem]:
    rows, total = service.list_students(
        session,
        paging,
        class_id=class_id,
        status=status_,
        search=search,
        added_by=added_by,
        session_id=session_id,
    )
    items = [
        StudentListItem(
            id=s.id,
            class_id=s.class_id,
            class_label=c.label,
            roll_no=s.roll_no,
            full_name=s.full_name,
            father_name=s.father_name,
            father_phone=s.father_phone,
            status=s.status,
            source=s.source,
            created_by_name=creator,
        )
        for s, c, creator in rows
    ]
    return Page(items=items, page=paging.page, limit=paging.limit, total=total)


@router.post("/students", status_code=status.HTTP_201_CREATED)
def add_student(data: StudentCreate, user: StaffUser, session: DbSession) -> StudentCreatedOut:
    created = service.add_student(
        session, user.actor, data, consent_confirmed=data.consent_confirmed, activate=data.activate
    )
    return _created_out(session, created)


@router.get("/students/{student_id}")
def get_student(student_id: uuid.UUID, user: AuthUser, session: DbSession) -> StudentOut:
    return student_out(session, service.ensure_can_view(session, user, student_id))


@router.patch("/students/{student_id}")
def update_student(
    student_id: uuid.UUID, data: StudentPatch, user: StaffUser, session: DbSession
) -> StudentCreatedOut:
    student, pin = service.update_student(session, user, student_id, data)
    return StudentCreatedOut(
        student=student_out(session, student),
        login_phone=student.father_phone if pin else None,
        one_time_pin=pin,
        login_existing=pin is None,
    )


@router.post("/students/{student_id}/activate")
def activate_student(
    student_id: uuid.UUID, user: StaffUser, session: DbSession
) -> StudentCreatedOut:
    return _created_out(session, service.activate_student(session, user, student_id))


@router.post("/students/{student_id}/subjects")
def change_subjects(
    student_id: uuid.UUID, data: SubjectsChange, user: HeadmasterUser, session: DbSession
) -> StudentOut:
    service.change_subjects(session, user.actor, student_id, data.subject_ids)
    return student_out(session, service.get_student(session, student_id))


@router.post("/students/{student_id}/leave")
def mark_left(
    student_id: uuid.UUID, data: LeaveIn, user: HeadmasterUser, session: DbSession
) -> StudentOut:
    return student_out(session, service.mark_left(session, user.actor, student_id, data.leave_date))


@router.post("/students/{student_id}/reset-pin")
def reset_pin(student_id: uuid.UUID, user: StaffUser, session: DbSession) -> OneTimePinOut:
    phone, pin, count = service.reset_pin(session, user.actor, student_id)
    return OneTimePinOut(login_phone=phone, one_time_pin=pin, linked_students=count)


@router.post("/auth/select-student")
def select_student(data: SelectStudentIn, user: AuthUser, session: DbSession) -> LinkedStudent:
    """Sibling picker: confirms the chosen child is linked to this login (404 otherwise)."""
    if user.role is not Role.STUDENT:
        raise Forbidden()
    service.ensure_can_view(session, user, data.student_id)
    return next(s for s in service.linked_students(session, user.id) if s.id == data.student_id)


# ------------------------------------------------------------------ intake


def _intake_out(session: Session, row: IntakeSubmission) -> IntakeOut:
    n = row.normalized
    suggested_class = uuid.UUID(n["class_id"]) if n.get("class_id") else None
    return IntakeOut(
        id=row.id,
        external_id=row.external_id,
        status=row.status,
        submitted_at=row.submitted_at,
        normalized=n,
        validation_errors=row.validation_errors,
        duplicate_student_ids=row.duplicate_student_ids,
        consent_given_at=row.consent_given_at,
        reviewed_at=row.reviewed_at,
        reviewed_by_name=service.creator_name(session, row.reviewed_by),
        reject_reason=row.reject_reason,
        student_id=row.student_id,
        suggested_class_id=suggested_class,
        suggested_subject_ids=[uuid.UUID(s) for s in n.get("subject_ids", [])],
    )


@webhook_router.post(
    "/google-form/{school_code}",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": IntakeAccepted, "description": "Already received (idempotent)"}},
)
async def google_form_webhook(
    school_code: str,
    request: Request,
    session: DbSession,
    x_timestamp: Annotated[str | None, Header()] = None,
    x_signature: Annotated[str | None, Header()] = None,
) -> JSONResponse:
    """Called by the Apps Script on every form submission. HMAC-signed, no user auth."""
    body = await request.body()
    received = await run_in_threadpool(
        intake.receive,
        session,
        school_code=school_code,
        body=body,
        timestamp=x_timestamp,
        signature=x_signature,
    )
    payload = IntakeAccepted(
        id=received.submission.id, status=received.submission.status, duplicate=not received.created
    )
    return JSONResponse(
        payload.model_dump(mode="json"),
        status_code=status.HTTP_201_CREATED if received.created else status.HTTP_200_OK,
    )


@intake_router.get("")
def list_intake(
    _: StaffUser,
    session: DbSession,
    paging: Paging,
    status_: Annotated[IntakeStatus | None, Query(alias="status")] = None,
) -> Page[IntakeOut]:
    rows, total = intake.list_submissions(session, paging, status=status_)
    return Page(
        items=[_intake_out(session, r) for r in rows],
        page=paging.page,
        limit=paging.limit,
        total=total,
    )


@intake_router.get("/{submission_id}")
def get_intake(submission_id: uuid.UUID, _: StaffUser, session: DbSession) -> IntakeOut:
    return _intake_out(session, intake.get_submission(session, submission_id))


@intake_router.post("/{submission_id}/approve")
def approve_intake(
    submission_id: uuid.UUID, data: IntakeApprove, user: StaffUser, session: DbSession
) -> StudentCreatedOut:
    _, created = intake.approve(session, user.actor, submission_id, data)
    return _created_out(session, created)


@intake_router.post("/{submission_id}/reject")
def reject_intake(
    submission_id: uuid.UUID, data: RejectIn, user: StaffUser, session: DbSession
) -> IntakeOut:
    return _intake_out(session, intake.reject(session, user.actor, submission_id, data.reason))

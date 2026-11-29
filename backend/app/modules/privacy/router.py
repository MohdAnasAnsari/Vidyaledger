import json
import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Response
from pydantic import BaseModel, ConfigDict

from app.core import clock
from app.core.db import DbSession
from app.modules.invoices import service as invoices_service
from app.modules.privacy import service
from app.modules.students.models import StudentStatus
from app.modules.users.deps import HeadmasterUser

router = APIRouter(prefix="/students/{student_id}", tags=["privacy"])


class AnonymizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Explicit "yes, I mean it": this can't be undone.
    confirm: Literal[True]


class AnonymizedOut(BaseModel):
    id: uuid.UUID
    full_name: str
    status: StudentStatus


@router.get("/export")
def export_student(student_id: uuid.UUID, _: HeadmasterUser, session: DbSession) -> Response:
    """Everything held about the student as a JSON file (DPDP access request)."""
    data = service.export_student(session, student_id)
    return Response(
        content=json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="student-{str(student_id)[:8]}-{clock.today_ist()}.json"'
            )
        },
    )


@router.post("/anonymize")
def anonymize_student(
    student_id: uuid.UUID,
    _: AnonymizeIn,
    user: HeadmasterUser,
    session: DbSession,
    background: BackgroundTasks,
) -> AnonymizedOut:
    """LEFT students only. Financial records stay; invoice PDFs are re-rendered without the name."""
    result = service.anonymize_student(session, user.actor, student_id)
    school_id = result.student.school_id
    for invoice_id in result.invoice_ids:
        background.add_task(invoices_service.render_in_background, school_id, invoice_id)
    out = AnonymizedOut(
        id=result.student.id, full_name=result.student.full_name, status=result.student.status
    )
    session.close()
    return out

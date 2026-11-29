import uuid

from fastapi import APIRouter, status

from app.core.db import DbSession
from app.modules.fees import service
from app.modules.fees.models import FeeDue
from app.modules.fees.schemas import (
    DueLineOut,
    DueOut,
    FeeItemClose,
    FeeItemIn,
    FeeItemOut,
    GenerateResult,
    LedgerOut,
    OverrideIn,
)
from app.modules.students import service as students_service
from app.modules.users.deps import AuthUser, HeadmasterUser

router = APIRouter(tags=["fees"])


@router.get("/fee-items")
def list_fee_items(
    _: HeadmasterUser,
    session: DbSession,
    class_id: uuid.UUID | None = None,
    include_closed: bool = False,
) -> list[FeeItemOut]:
    items = service.list_items(session, class_id=class_id, include_closed=include_closed)
    return [FeeItemOut.model_validate(i) for i in items]


@router.post("/fee-items", status_code=status.HTTP_201_CREATED)
def create_fee_item(data: FeeItemIn, user: HeadmasterUser, session: DbSession) -> FeeItemOut:
    return FeeItemOut.model_validate(service.create_item(session, user.actor, data))


@router.post("/fee-items/{item_id}/close")
def close_fee_item(
    item_id: uuid.UUID, data: FeeItemClose, user: HeadmasterUser, session: DbSession
) -> FeeItemOut:
    return FeeItemOut.model_validate(
        service.close_item(session, user.actor, item_id, data.effective_to_month)
    )


def _dues_out(session: DbSession, dues: list[FeeDue]) -> list[DueOut]:
    lines = service.due_lines(session, [d.id for d in dues])
    return [
        DueOut(
            id=d.id,
            month=d.month,
            computed_amount_paise=d.computed_amount_paise,
            final_amount_paise=d.final_amount_paise,
            paid_amount_paise=d.paid_amount_paise,
            outstanding_paise=d.outstanding_paise,
            status=d.status,
            override_reason=d.override_reason,
            overridden_at=d.overridden_at,
            lines=[DueLineOut.model_validate(line) for line in lines.get(d.id, [])],
        )
        for d in dues
    ]


@router.get("/students/{student_id}/dues")
def student_ledger(student_id: uuid.UUID, user: AuthUser, session: DbSession) -> LedgerOut:
    """Month-by-month dues. Staff: any student; student logins: linked children only."""
    student = students_service.ensure_can_view(session, user, student_id)
    service.ensure_student_month(session, student)
    dues = service.student_dues(session, student.id)
    return LedgerOut(
        student_id=student.id,
        dues=_dues_out(session, dues),
        total_pending_paise=sum(d.outstanding_paise for d in dues),
        credit_paise=service.credit_balance(session, student.id),
        missing_months=[m.strftime("%Y-%m") for m in service.missing_months(session, student)],
    )


@router.patch("/dues/{due_id}/override")
def override_due(
    due_id: uuid.UUID, data: OverrideIn, user: HeadmasterUser, session: DbSession
) -> DueOut:
    due = service.override_due(session, user.actor, due_id, data.final_amount_paise, data.reason)
    return _dues_out(session, [due])[0]


@router.post("/students/{student_id}/dues/generate-from-join")
def generate_from_join(
    student_id: uuid.UUID, user: HeadmasterUser, session: DbSession
) -> list[GenerateResult]:
    created = service.backfill_from_join(session, user.actor, student_id)
    return [GenerateResult(month=d.month.strftime("%Y-%m"), created=1) for d in created]

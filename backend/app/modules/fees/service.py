"""Fee configuration, monthly dues and credit (brief §8.2, §8.3).

Rules that matter:
- Monthly fee = Σ active CLASS items of the student's class + Σ active SUBJECT items for
  subjects the student takes in that month.
- Dues are generated once per (student, month) and never recomputed automatically; the HM
  can override with a reason. A ₹0 month still gets a PAID row (D-027).
- Credit = Σ active payments - Σ their allocations. Credit is applied FIFO to the oldest
  outstanding dues whenever new dues appear or a payment changes.
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.audit import Actor
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.tenancy import current_tenant
from app.modules.academics import service as academics_service
from app.modules.fees.models import (
    DueStatus,
    FeeDue,
    FeeDueLine,
    FeeItem,
    FeeScope,
    StudentCredit,
)
from app.modules.fees.schemas import FeeItemIn
from app.modules.payments.models import (
    AllocationSource,
    Payment,
    PaymentAllocation,
    PaymentStatus,
)
from app.modules.students import service as students_service
from app.modules.students.models import Student, StudentStatus

_ITEM_FIELDS = (
    "class_id",
    "scope",
    "subject_id",
    "name",
    "monthly_amount_paise",
    "effective_from_month",
    "effective_to_month",
)


def current_month() -> date:
    return clock.month_start(clock.today_ist())


# ------------------------------------------------------------------ fee items


def list_items(
    session: Session, *, class_id: uuid.UUID | None, include_closed: bool
) -> list[FeeItem]:
    stmt = select(FeeItem).where(FeeItem.is_active.is_(True))
    if class_id:
        stmt = stmt.where(FeeItem.class_id == class_id)
    if not include_closed:
        now = current_month()
        stmt = stmt.where(
            (FeeItem.effective_to_month.is_(None)) | (FeeItem.effective_to_month >= now)
        )
    return list(
        session.scalars(stmt.order_by(FeeItem.scope, FeeItem.name, FeeItem.effective_from_month))
    )


def _get_item(session: Session, item_id: uuid.UUID) -> FeeItem:
    item = session.scalar(select(FeeItem).where(FeeItem.id == item_id))
    if item is None:
        raise NotFound("Fee item not found.")
    return item


def _overlapping(
    session: Session, data: FeeItemIn, name: str, *, exclude_id: uuid.UUID | None
) -> FeeItem | None:
    """An item that would bill the same thing twice in some month.

    One item per subject at a time. Class-wide items may coexist (e.g. Tuition fee and
    Computer lab) as long as their names differ; `compute_lines` adds them all up.
    """
    stmt = select(FeeItem).where(
        FeeItem.class_id == data.class_id,
        FeeItem.scope == data.scope,
        FeeItem.is_active.is_(True),
        (FeeItem.effective_to_month.is_(None))
        | (FeeItem.effective_to_month >= data.effective_from_month),
    )
    if data.subject_id:
        stmt = stmt.where(FeeItem.subject_id == data.subject_id)
    else:
        stmt = stmt.where(
            FeeItem.subject_id.is_(None),
            func.lower(func.trim(FeeItem.name)) == name.strip().lower(),
        )
    if exclude_id:
        stmt = stmt.where(FeeItem.id != exclude_id)
    return session.scalar(stmt.limit(1))


def create_item(session: Session, actor: Actor, data: FeeItemIn) -> FeeItem:
    cls = academics_service.get_class(session, data.class_id)
    name = data.name
    if data.scope is FeeScope.SUBJECT:
        if data.subject_id is None:
            raise ValidationFailed("Choose the subject.", code="SUBJECT_REQUIRED")
        if data.subject_id not in academics_service.class_subject_ids(session, cls.id):
            raise ValidationFailed(
                "This subject isn't offered in the class.", code="SUBJECT_NOT_IN_CLASS"
            )
        name = name or academics_service.get_subjects(session, {data.subject_id})[0].name
    else:
        if data.subject_id is not None:
            raise ValidationFailed("Class-wide items have no subject.", code="SUBJECT_NOT_ALLOWED")
        name = name or "Tuition fee"

    if data.replaces_id:
        old = _get_item(session, data.replaces_id)
        if (old.class_id, old.scope, old.subject_id) != (
            data.class_id,
            data.scope,
            data.subject_id,
        ):
            raise ValidationFailed("Can only replace the same fee item.", code="REPLACE_MISMATCH")
        if data.effective_from_month <= old.effective_from_month:
            raise ValidationFailed(
                "The new amount must start after the old one started.", code="REPLACE_TOO_EARLY"
            )
        close_month = clock.add_months(data.effective_from_month, -1)
        if old.effective_to_month is not None and old.effective_to_month < close_month:
            raise ValidationFailed("That fee item already ended.", code="REPLACE_ENDED")
        before = audit.snapshot(old, *_ITEM_FIELDS)
        old.effective_to_month = close_month
        old.updated_by = actor.user_id
        audit.record(
            session,
            school_id=old.school_id,
            actor=actor,
            action="CLOSE",
            entity_type="fee_item",
            entity_id=old.id,
            before={"effective_to_month": before["effective_to_month"]},
            after={"effective_to_month": close_month.isoformat()},
        )
        session.flush()

    existing = _overlapping(session, data, name, exclude_id=data.replaces_id)
    if existing is not None:
        tail = "." if data.scope is FeeScope.SUBJECT else ", or give the new fee another name."
        raise Conflict(
            f"'{existing.name}' is already set for this class. Use 'Change amount' on it{tail}",
            code="FEE_ITEM_OVERLAP",
            details={"existing_id": str(existing.id), "existing_name": existing.name},
        )
    item = FeeItem(
        school_id=current_tenant(session),
        session_id=cls.session_id,
        class_id=cls.id,
        scope=data.scope,
        subject_id=data.subject_id,
        name=name,
        monthly_amount_paise=data.monthly_amount_paise,
        effective_from_month=data.effective_from_month,
        created_by=actor.user_id,
    )
    session.add(item)
    session.flush()
    audit.record(
        session,
        school_id=item.school_id,
        actor=actor,
        action="CREATE",
        entity_type="fee_item",
        entity_id=item.id,
        after={**audit.snapshot(item, *_ITEM_FIELDS), "replaces_id": data.replaces_id},
    )
    session.commit()
    return item


def close_item(session: Session, actor: Actor, item_id: uuid.UUID, to_month: date) -> FeeItem:
    item = _get_item(session, item_id)
    if to_month < item.effective_from_month:
        raise ValidationFailed("End month is before the start month.", code="DATES_INVALID")
    before = item.effective_to_month
    item.effective_to_month = to_month
    item.updated_by = actor.user_id
    audit.record(
        session,
        school_id=item.school_id,
        actor=actor,
        action="CLOSE",
        entity_type="fee_item",
        entity_id=item.id,
        before={"effective_to_month": before.isoformat() if before else None},
        after={"effective_to_month": to_month.isoformat()},
    )
    session.commit()
    return item


# ------------------------------------------------------------------ computation


@dataclass(frozen=True, slots=True)
class Line:
    item_id: uuid.UUID
    description: str
    amount_paise: int


def _active_in(item: FeeItem, month: date) -> bool:
    return item.effective_from_month <= month and (
        item.effective_to_month is None or item.effective_to_month >= month
    )


def compute_lines(
    items: list[FeeItem], class_id: uuid.UUID, subject_ids: set[uuid.UUID], month: date
) -> list[Line]:
    lines: list[Line] = []
    for item in items:
        if item.class_id != class_id or not item.is_active or not _active_in(item, month):
            continue
        if item.scope is FeeScope.SUBJECT and item.subject_id not in subject_ids:
            continue
        lines.append(Line(item.id, item.name, item.monthly_amount_paise))
    return sorted(lines, key=lambda line: (line.description, str(line.item_id)))


def is_billable(student: Student, month: date) -> bool:
    if student.deleted_at is not None or student.status is StudentStatus.PENDING:
        return False
    if month < clock.month_start(student.join_date):
        return False
    return not (student.leave_date and month > clock.month_start(student.leave_date))


def _items_for(session: Session, class_ids: set[uuid.UUID], month: date) -> list[FeeItem]:
    if not class_ids:
        return []
    return list(
        session.scalars(
            select(FeeItem).where(
                FeeItem.class_id.in_(class_ids),
                FeeItem.is_active.is_(True),
                FeeItem.effective_from_month <= month,
                (FeeItem.effective_to_month.is_(None)) | (FeeItem.effective_to_month >= month),
            )
        )
    )


def _insert_due(
    session: Session, student: Student, month: date, lines: list[Line], actor: Actor
) -> FeeDue | None:
    total = sum(line.amount_paise for line in lines)
    due = FeeDue(
        school_id=student.school_id,
        student_id=student.id,
        month=month,
        computed_amount_paise=total,
        final_amount_paise=total,
        paid_amount_paise=0,
        status=DueStatus.PAID if total == 0 else DueStatus.DUE,
        created_by=actor.user_id,
    )
    try:
        with session.begin_nested():
            session.add(due)
            session.flush()
    except IntegrityError:
        return None  # already generated (concurrent run): idempotent
    for line in lines:
        session.add(
            FeeDueLine(
                school_id=student.school_id,
                fee_due_id=due.id,
                fee_item_id=line.item_id,
                description=line.description,
                amount_paise=line.amount_paise,
            )
        )
    return due


def generate_for(
    session: Session, students: list[Student], month: date, actor: Actor
) -> list[FeeDue]:
    if month > current_month():
        raise ValidationFailed("Dues can't be generated for a future month.", code="FUTURE_MONTH")
    billable = [s for s in students if is_billable(s, month)]
    if not billable:
        return []
    existing = set(
        session.scalars(
            select(FeeDue.student_id).where(
                FeeDue.month == month, FeeDue.student_id.in_([s.id for s in billable])
            )
        )
    )
    todo = [s for s in billable if s.id not in existing]
    if not todo:
        return []
    items = _items_for(session, {s.class_id for s in todo}, month)
    subjects = students_service.subjects_by_student_in_month(session, [s.id for s in todo], month)
    created: list[FeeDue] = []
    for student in todo:
        lines = compute_lines(items, student.class_id, subjects.get(student.id, set()), month)
        due = _insert_due(session, student, month, lines, actor)
        if due is not None:
            created.append(due)
    session.flush()
    for student_id in {d.student_id for d in created}:
        apply_credit(session, actor, student_id)
    return created


def generate_month(session: Session, month: date, actor: Actor | None = None) -> list[FeeDue]:
    """Dues for every billable student of the session's school. Idempotent; caller commits."""
    actor = actor or Actor.system()
    next_month = clock.add_months(month, 1)
    students = list(
        session.scalars(
            select(Student).where(
                Student.status.in_([StudentStatus.ACTIVE, StudentStatus.LEFT]),
                Student.deleted_at.is_(None),
                Student.join_date < next_month,
                (Student.leave_date.is_(None)) | (Student.leave_date >= month),
            )
        )
    )
    return generate_for(session, students, month, actor)


def ensure_student_month(session: Session, student: Student, month: date | None = None) -> None:
    """Lazy generation when someone opens the ledger (brief §8.3). Commits if it created one."""
    month = month or current_month()
    if is_billable(student, month) and generate_for(session, [student], month, Actor.system()):
        session.commit()


def missing_months(session: Session, student: Student) -> list[date]:
    """Billable months since joining that have no due (backdated joins), oldest first."""
    if student.status is StudentStatus.PENDING:
        return []
    start = clock.month_start(student.join_date)
    end = current_month()
    if student.leave_date:
        end = min(end, clock.month_start(student.leave_date))
    have = set(session.scalars(select(FeeDue.month).where(FeeDue.student_id == student.id)))
    months: list[date] = []
    month = start
    while month <= end:
        if month not in have:
            months.append(month)
        month = clock.add_months(month, 1)
    return months


def backfill_from_join(session: Session, actor: Actor, student_id: uuid.UUID) -> list[FeeDue]:
    """The HM's explicit 'Generate dues from join month' (never silent, brief §8.3)."""
    student = students_service.get_student(session, student_id)
    created: list[FeeDue] = []
    for month in missing_months(session, student):
        created += generate_for(session, [student], month, actor)
    if created:
        audit.record(
            session,
            school_id=student.school_id,
            actor=actor,
            action="GENERATE_DUES",
            entity_type="student",
            entity_id=student.id,
            after={"months": [d.month.isoformat() for d in created]},
        )
    session.commit()
    return created


# ------------------------------------------------------------------ dues & payments


def get_due(session: Session, due_id: uuid.UUID) -> FeeDue:
    due = session.scalar(select(FeeDue).where(FeeDue.id == due_id))
    if due is None:
        raise NotFound("Due not found.")
    return due


def recompute_due(session: Session, due: FeeDue) -> None:
    """paid = Σ allocations of ACTIVE payments; status follows."""
    paid = session.scalar(
        select(func.coalesce(func.sum(PaymentAllocation.amount_paise), 0))
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .where(PaymentAllocation.fee_due_id == due.id, Payment.status == PaymentStatus.ACTIVE)
    )
    due.paid_amount_paise = int(paid or 0)
    if due.status is DueStatus.VOID:
        return
    if due.final_amount_paise == 0:
        due.status = DueStatus.WAIVED if due.override_reason else DueStatus.PAID
    elif due.paid_amount_paise >= due.final_amount_paise:
        due.status = DueStatus.PAID
    elif due.paid_amount_paise > 0:
        due.status = DueStatus.PARTIAL
    else:
        due.status = DueStatus.DUE


def outstanding_dues(
    session: Session, student_id: uuid.UUID, months: list[date] | None = None
) -> list[FeeDue]:
    stmt = select(FeeDue).where(
        FeeDue.student_id == student_id,
        FeeDue.status.in_([DueStatus.DUE, DueStatus.PARTIAL]),
    )
    if months is not None:
        stmt = stmt.where(FeeDue.month.in_(months))
    return list(session.scalars(stmt.order_by(FeeDue.month)))


def pending_total(session: Session, student_id: uuid.UUID) -> int:
    return sum(d.outstanding_paise for d in outstanding_dues(session, student_id))


def payment_remainders(session: Session, student_id: uuid.UUID) -> list[tuple[Payment, int]]:
    """Active payments with money not yet allocated, oldest first."""
    allocated = (
        select(
            PaymentAllocation.payment_id.label("payment_id"),
            func.sum(PaymentAllocation.amount_paise).label("total"),
        )
        .group_by(PaymentAllocation.payment_id)
        .subquery()
    )
    rows = session.execute(
        select(Payment, func.coalesce(allocated.c.total, 0))
        .outerjoin(allocated, allocated.c.payment_id == Payment.id)
        .where(Payment.student_id == student_id, Payment.status == PaymentStatus.ACTIVE)
        .order_by(Payment.paid_on, Payment.created_at)
    ).tuples()
    out = []
    for payment, used in rows:
        remaining = payment.amount_paise - int(used or 0)
        if remaining > 0:
            out.append((payment, remaining))
    return out


def credit_balance(session: Session, student_id: uuid.UUID) -> int:
    return sum(remaining for _, remaining in payment_remainders(session, student_id))


def refresh_credit_cache(session: Session, student_id: uuid.UUID, school_id: uuid.UUID) -> int:
    balance = credit_balance(session, student_id)
    row = session.scalar(select(StudentCredit).where(StudentCredit.student_id == student_id))
    if row is None:
        session.add(
            StudentCredit(school_id=school_id, student_id=student_id, balance_paise=balance)
        )
    else:
        row.balance_paise = balance
    return balance


def lock_student(session: Session, student_id: uuid.UUID) -> Student:
    """Serialise money operations per student (payment vs. credit application)."""
    student = session.scalar(
        select(Student)
        .where(Student.id == student_id, Student.deleted_at.is_(None))
        .with_for_update()
    )
    if student is None:
        raise NotFound("Student not found.")
    return student


@dataclass
class _Lot:
    payment: Payment
    remaining: int


def apply_credit(session: Session, actor: Actor, student_id: uuid.UUID) -> int:
    """Spend the student's credit on outstanding dues, oldest month first. Caller commits."""
    student = lock_student(session, student_id)
    remainders = payment_remainders(session, student_id)
    if not remainders:
        return 0
    applied = 0
    months: list[str] = []
    queue = [_Lot(payment, remaining) for payment, remaining in remainders]
    for due in outstanding_dues(session, student_id):
        need = due.outstanding_paise
        while need > 0 and queue:
            lot = queue[0]
            take = min(need, lot.remaining)
            session.add(
                PaymentAllocation(
                    school_id=student.school_id,
                    payment_id=lot.payment.id,
                    fee_due_id=due.id,
                    amount_paise=take,
                    source=AllocationSource.CREDIT,
                )
            )
            need -= take
            applied += take
            lot.remaining -= take
            if lot.remaining == 0:
                queue.pop(0)
        session.flush()
        recompute_due(session, due)
        if due.paid_amount_paise:
            months.append(due.month.isoformat())
        if not queue:
            break
    if applied:
        refresh_credit_cache(session, student_id, student.school_id)
        audit.record(
            session,
            school_id=student.school_id,
            actor=actor,
            action="CREDIT_APPLIED",
            entity_type="student",
            entity_id=student_id,
            after={"amount_paise": applied, "months": months},
        )
    return applied


def override_due(
    session: Session, actor: Actor, due_id: uuid.UUID, final_amount: int, reason: str
) -> FeeDue:
    due = get_due(session, due_id)
    lock_student(session, due.student_id)
    if final_amount < due.paid_amount_paise:
        raise ValidationFailed(
            "The new amount is less than what was already paid. Void that payment first.",
            code="OVERRIDE_BELOW_PAID",
            details={"paid_paise": due.paid_amount_paise},
        )
    before = {"final_amount_paise": due.final_amount_paise, "override_reason": due.override_reason}
    due.final_amount_paise = final_amount
    due.override_reason = reason
    due.overridden_by = actor.user_id
    due.overridden_at = clock.utcnow()
    due.updated_by = actor.user_id
    recompute_due(session, due)
    audit.record(
        session,
        school_id=due.school_id,
        actor=actor,
        action="OVERRIDE",
        entity_type="fee_due",
        entity_id=due.id,
        before=before,
        after={"final_amount_paise": final_amount, "override_reason": reason},
    )
    session.flush()
    apply_credit(session, actor, due.student_id)
    session.commit()
    return due


def due_lines(session: Session, due_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[FeeDueLine]]:
    out: dict[uuid.UUID, list[FeeDueLine]] = {d: [] for d in due_ids}
    if not due_ids:
        return out
    for line in session.scalars(
        select(FeeDueLine)
        .where(FeeDueLine.fee_due_id.in_(due_ids))
        .order_by(FeeDueLine.description)
    ):
        out[line.fee_due_id].append(line)
    return out


def student_dues(session: Session, student_id: uuid.UUID) -> list[FeeDue]:
    return list(
        session.scalars(
            select(FeeDue).where(FeeDue.student_id == student_id).order_by(FeeDue.month.desc())
        )
    )

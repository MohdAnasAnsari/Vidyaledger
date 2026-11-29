import re
import uuid
from dataclasses import dataclass
from datetime import date
from urllib.parse import quote, urlencode

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.money import format_inr
from app.core.pagination import PageParams, paginate
from app.core.tenancy import current_tenant
from app.modules.academics import service as academics_service
from app.modules.fees import service as fees_service
from app.modules.notifications import service as notifications_service
from app.modules.payments import service as payments_service
from app.modules.payments.models import Payment, PaymentMode, PaymentStatus
from app.modules.payments.schemas import PaymentIn
from app.modules.schools import service as schools_service
from app.modules.students import service as students_service
from app.modules.students.models import Student, StudentStatus
from app.modules.upi.models import ClaimStatus, PaymentClaim
from app.modules.users.deps import CurrentUser
from app.modules.users.models import Role, User

# ------------------------------------------------------------------ pay link


@dataclass
class UpiIntent:
    uri: str
    vpa: str
    payee_name: str
    amount_paise: int
    note: str
    month: date | None


def _note(student: Student, class_label: str, month: date | None) -> str:
    """Transaction note the HM will see in the UPI statement: '6A-R12-2026-11'. UPI apps
    accept only plain characters here, so everything else is dropped."""
    who = f"R{student.roll_no}" if student.roll_no is not None else student.full_name.split()[0]
    raw = f"{class_label}-{who}-{month.strftime('%Y-%m') if month else 'ALL'}"
    return re.sub(r"[^A-Za-z0-9-]", "", raw)[:50]


def intent(
    session: Session, user: CurrentUser, student_id: uuid.UUID, month: date | None
) -> UpiIntent:
    student = students_service.ensure_can_view(session, user, student_id)
    settings = schools_service.get_settings(session)
    if not settings.upi_vpa:
        raise Conflict("The school hasn't set a UPI ID yet.", code="UPI_NOT_CONFIGURED")
    fees_service.ensure_student_month(session, student)
    dues = fees_service.outstanding_dues(session, student.id, [month] if month else None)
    amount = sum(d.outstanding_paise for d in dues)
    if amount <= 0:
        raise ValidationFailed("Nothing is pending for this selection.", code="NOTHING_TO_PAY")
    note = _note(student, academics_service.get_class(session, student.class_id).label, month)
    query = urlencode(
        {
            "pa": settings.upi_vpa,
            "pn": settings.name,
            "am": f"{amount / 100:.2f}",
            "cu": "INR",
            "tn": note,
        },
        quote_via=quote,
    )
    return UpiIntent(
        uri=f"upi://pay?{query}",
        vpa=settings.upi_vpa,
        payee_name=settings.name,
        amount_paise=amount,
        note=note,
        month=month,
    )


# ------------------------------------------------------------------ claims


def normalise_reference(value: str) -> str:
    return re.sub(r"\s+", "", value).upper()


def _headmaster_ids(session: Session) -> list[uuid.UUID]:
    return list(
        session.scalars(
            select(User.id).where(
                User.role == Role.HEADMASTER, User.is_active.is_(True), User.deleted_at.is_(None)
            )
        )
    )


def _reference_used(session: Session, reference: str) -> bool:
    live_claim = session.scalar(
        select(PaymentClaim.id).where(
            PaymentClaim.reference == reference, PaymentClaim.status != ClaimStatus.REJECTED
        )
    )
    paid = session.scalar(
        select(Payment.id).where(
            func.upper(func.replace(Payment.reference, " ", "")) == reference,
            Payment.status == PaymentStatus.ACTIVE,
        )
    )
    return live_claim is not None or paid is not None


@dataclass
class NewClaim:
    amount_paise: int
    reference: str
    paid_on: date
    months: list[str]
    note: str | None


def create_claim(
    session: Session, user: CurrentUser, student_id: uuid.UUID, data: NewClaim
) -> PaymentClaim:
    student = students_service.ensure_can_view(session, user, student_id)
    if student.status is not StudentStatus.ACTIVE:
        raise Conflict(
            "Payments can be claimed only for active students.", code="STUDENT_NOT_ACTIVE"
        )
    if data.paid_on > clock.today_ist():
        raise ValidationFailed("The payment date can't be in the future.", code="PAID_ON_FUTURE")
    reference = normalise_reference(data.reference)
    if _reference_used(session, reference):
        raise Conflict("This UPI reference has already been submitted.", code="DUPLICATE_REFERENCE")
    school_id = current_tenant(session)
    claim = PaymentClaim(
        school_id=school_id,
        student_id=student.id,
        claimed_by=user.id,
        amount_paise=data.amount_paise,
        reference=reference,
        paid_on=data.paid_on,
        months=sorted(set(data.months)),
        note=data.note,
        created_by=user.id,
    )
    session.add(claim)
    try:
        session.flush()
    except IntegrityError as exc:  # two submits with the same UTR at once
        session.rollback()
        raise Conflict(
            "This UPI reference has already been submitted.", code="DUPLICATE_REFERENCE"
        ) from exc
    audit.record(
        session,
        school_id=school_id,
        actor=user.actor,
        action="CREATE",
        entity_type="payment_claim",
        entity_id=claim.id,
        after={
            "student_id": str(student.id),
            "amount_paise": claim.amount_paise,
            "reference": reference,
            "paid_on": claim.paid_on.isoformat(),
        },
    )
    notifications_service.notify(
        session,
        _headmaster_ids(session),
        type="PAYMENT_CLAIM",
        title="UPI payment to verify",
        body=f"{student.full_name}: {format_inr(claim.amount_paise)} (ref {reference}).",
        deep_link="/payment-claims",
        payload={"claim_id": str(claim.id)},
    )
    session.commit()
    return claim


def _locked(session: Session, claim_id: uuid.UUID) -> PaymentClaim:
    claim = session.scalar(
        select(PaymentClaim).where(PaymentClaim.id == claim_id).with_for_update()
    )
    if claim is None:
        raise NotFound("Claim not found.")
    if claim.status is not ClaimStatus.PENDING:
        raise Conflict("This claim has already been decided.", code="CLAIM_DECIDED")
    return claim


def approve(
    session: Session,
    user: CurrentUser,
    claim_id: uuid.UUID,
    *,
    amount_paise: int | None,
    months: list[str] | None,
) -> tuple[PaymentClaim, payments_service.Recorded]:
    """Turn the claim into a normal UPI payment (FIFO or the claimed months), with invoice.
    The claim row stays locked until record_payment commits, so it lands in the same commit as
    the payment and a second approval waits, then sees CLAIM_DECIDED."""
    claim = _locked(session, claim_id)
    claim.status = ClaimStatus.APPROVED
    claim.decided_by = user.id
    claim.decided_at = clock.utcnow()
    claim.updated_by = user.id
    audit.record(
        session,
        school_id=claim.school_id,
        actor=user.actor,
        action="APPROVE",
        entity_type="payment_claim",
        entity_id=claim.id,
        before={"status": ClaimStatus.PENDING.value},
        after={"status": ClaimStatus.APPROVED.value},
    )
    recorded = payments_service.record_payment(
        session,
        user,
        claim.student_id,
        PaymentIn(
            amount_paise=amount_paise or claim.amount_paise,
            paid_on=claim.paid_on,
            mode=PaymentMode.UPI,
            reference=claim.reference,
            note=claim.note,
            months=(claim.months or None) if months is None else (months or None),
            confirm_large_amount=True,
        ),
        idempotency_key=f"claim:{claim.id}",
    )
    claim.payment_id = recorded.payment.id
    session.commit()
    return claim, recorded


def reject(session: Session, user: CurrentUser, claim_id: uuid.UUID, reason: str) -> PaymentClaim:
    claim = _locked(session, claim_id)
    claim.status = ClaimStatus.REJECTED
    claim.reject_reason = reason
    claim.decided_by = user.id
    claim.decided_at = clock.utcnow()
    claim.updated_by = user.id
    audit.record(
        session,
        school_id=claim.school_id,
        actor=user.actor,
        action="REJECT",
        entity_type="payment_claim",
        entity_id=claim.id,
        before={"status": ClaimStatus.PENDING.value},
        after={"status": ClaimStatus.REJECTED.value, "reason": reason},
    )
    family = students_service.linked_user_ids(session, [claim.student_id])[claim.student_id]
    notifications_service.notify(
        session,
        family,
        type="PAYMENT_CLAIM_REJECTED",
        title="UPI payment not verified",
        body=f"{format_inr(claim.amount_paise)} (ref {claim.reference}): {reason}",
        deep_link="/fees",
        payload={"claim_id": str(claim.id)},
    )
    session.commit()
    return claim


def list_for_student(
    session: Session, user: CurrentUser, student_id: uuid.UUID
) -> list[PaymentClaim]:
    students_service.ensure_can_view(session, user, student_id)
    return list(
        session.scalars(
            select(PaymentClaim)
            .where(PaymentClaim.student_id == student_id)
            .order_by(PaymentClaim.created_at.desc())
            .limit(50)
        )
    )


def listing(
    session: Session, params: PageParams, status: ClaimStatus | None
) -> tuple[list[PaymentClaim], int]:
    stmt = select(PaymentClaim)
    if status is not None:
        stmt = stmt.where(PaymentClaim.status == status)
    return paginate(session, stmt.order_by(PaymentClaim.created_at.desc()), params)


def pending_count(session: Session) -> int:
    return (
        session.scalar(
            select(func.count(PaymentClaim.id)).where(PaymentClaim.status == ClaimStatus.PENDING)
        )
        or 0
    )


def students_by_id(session: Session, student_ids: set[uuid.UUID]) -> dict[uuid.UUID, Student]:
    if not student_ids:
        return {}
    return {s.id: s for s in session.scalars(select(Student).where(Student.id.in_(student_ids)))}

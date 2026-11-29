import hashlib
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.audit import Actor
from app.core.errors import Conflict
from app.modules.academics import service as academics_service
from app.modules.academics.models import Subject
from app.modules.attendance.models import StudentAttendance
from app.modules.fees import service as fees_service
from app.modules.invoices.models import Invoice
from app.modules.notices.models import Notice, NoticeRecipient
from app.modules.notifications.models import Notification, PushSubscription
from app.modules.payments import service as payments_service
from app.modules.students import service as students_service
from app.modules.students.models import (
    IntakeSubmission,
    Student,
    StudentStatus,
    StudentSubject,
    StudentUserLink,
)
from app.modules.upi.models import PaymentClaim
from app.modules.users import service as users_service
from app.modules.users.models import User

ANONYMIZED_PREFIX = "Former student #"


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def export_student(session: Session, student_id: uuid.UUID) -> dict[str, Any]:
    """Everything the school holds about one student, as plain JSON (DPDP access request)."""
    s = students_service.get_student(session, student_id)
    cls = academics_service.get_class(session, s.class_id)
    subjects = {sub.id: sub.name for sub in session.scalars(select(Subject))}
    dues = fees_service.student_dues(session, s.id)
    lines = fees_service.due_lines(session, [d.id for d in dues])
    payments = payments_service.list_payments(session, s.id)
    allocations = payments_service.allocations_for(session, [p.id for p in payments])
    invoices = {
        i.payment_id: i.invoice_no
        for i in session.scalars(select(Invoice).where(Invoice.student_id == s.id))
    }
    logins = session.scalars(
        select(User)
        .join(StudentUserLink, StudentUserLink.user_id == User.id)
        .where(StudentUserLink.student_id == s.id)
    ).all()
    notices = session.execute(
        select(Notice.title, Notice.type, Notice.created_at, NoticeRecipient.read_at)
        .join(NoticeRecipient, NoticeRecipient.notice_id == Notice.id)
        .where(NoticeRecipient.student_id == s.id)
        .order_by(Notice.created_at)
    ).all()
    return {
        "exported_at": clock.utcnow().isoformat(),
        "student": {
            "id": str(s.id),
            "full_name": s.full_name,
            "father_name": s.father_name,
            "father_phone": s.father_phone,
            "student_phone": s.student_phone,
            "address": s.address,
            "dob": _iso(s.dob),
            "class": cls.label,
            "roll_no": s.roll_no,
            "status": s.status.value,
            "join_date": _iso(s.join_date),
            "leave_date": _iso(s.leave_date),
            "source": s.source.value,
            "consent_given_at": _iso(s.consent_given_at),
            "created_at": _iso(s.created_at),
        },
        "logins": [{"phone": u.phone, "name": u.full_name, "active": u.is_active} for u in logins],
        "subjects": [
            {
                "subject": subjects.get(row.subject_id, str(row.subject_id)),
                "from_month": _iso(row.from_month),
                "to_month": _iso(row.to_month),
            }
            for row in session.scalars(
                select(StudentSubject)
                .where(StudentSubject.student_id == s.id)
                .order_by(StudentSubject.from_month)
            )
        ],
        "dues": [
            {
                "month": _iso(d.month),
                "amount_paise": d.final_amount_paise,
                "paid_paise": d.paid_amount_paise,
                "status": d.status.value,
                "override_reason": d.override_reason,
                "lines": [
                    {"description": ln.description, "amount_paise": ln.amount_paise}
                    for ln in lines.get(d.id, [])
                ],
            }
            for d in dues
        ],
        "payments": [
            {
                "paid_on": _iso(p.paid_on),
                "amount_paise": p.amount_paise,
                "mode": p.mode.value,
                "reference": p.reference,
                "status": p.status.value,
                "void_reason": p.void_reason,
                "invoice_no": invoices.get(p.id),
                "allocations": [
                    {"month": _iso(due.month), "amount_paise": a.amount_paise}
                    for a, due in allocations.get(p.id, [])
                ],
            }
            for p in payments
        ],
        "payment_claims": [
            {
                "paid_on": _iso(c.paid_on),
                "amount_paise": c.amount_paise,
                "reference": c.reference,
                "status": c.status.value,
            }
            for c in session.scalars(select(PaymentClaim).where(PaymentClaim.student_id == s.id))
        ],
        "attendance": [
            {"date": _iso(day), "status": status.value}
            for day, status in session.execute(
                select(StudentAttendance.date, StudentAttendance.status)
                .where(StudentAttendance.student_id == s.id)
                .order_by(StudentAttendance.date)
            ).tuples()
        ],
        "notices_received": [
            {
                "title": title,
                "type": kind.value,
                "sent_at": _iso(sent),
                "read_at": _iso(read),
            }
            for title, kind, sent, read in notices
        ],
    }


def _placeholder_phone(seed: uuid.UUID) -> str:
    """Never a real mobile (starts with 0), stable per id, so unique constraints still hold."""
    digest = int(hashlib.sha256(seed.bytes).hexdigest(), 16)
    return f"0{digest % 10**9:09d}"


@dataclass
class Anonymized:
    student: Student
    invoice_ids: list[uuid.UUID]


def anonymize_student(session: Session, actor: Actor, student_id: uuid.UUID) -> Anonymized:
    """Replace a LEFT student's personal data; keep dues, payments, invoices and attendance
    (financial records) under 'Former student #<id>'. Family logins with no other child are
    switched off and scrubbed; a login shared with siblings just loses the link."""
    student = students_service.get_student(session, student_id)
    if student.status is not StudentStatus.LEFT:
        raise Conflict("Only students who have left can be anonymized.", code="STUDENT_NOT_LEFT")
    if student.full_name.startswith(ANONYMIZED_PREFIX):
        raise Conflict("This student is already anonymized.", code="ALREADY_ANONYMIZED")

    student.full_name = f"{ANONYMIZED_PREFIX}{str(student.id)[:8]}"
    student.father_name = "Former parent"
    student.father_phone = _placeholder_phone(student.id)
    student.student_phone = None
    student.address = None
    student.dob = None
    student.updated_by = actor.user_id

    for submission in session.scalars(
        select(IntakeSubmission).where(IntakeSubmission.student_id == student.id)
    ):
        submission.raw_payload = {}
        submission.normalized = {}
        submission.validation_errors = []

    deactivated = 0
    links = list(
        session.scalars(select(StudentUserLink).where(StudentUserLink.student_id == student.id))
    )
    for link in links:
        others = session.scalar(
            select(func.count(StudentUserLink.id)).where(
                StudentUserLink.user_id == link.user_id,
                StudentUserLink.student_id != student.id,
            )
        )
        session.delete(link)
        if others:
            continue  # siblings still use this login
        login = session.get(User, link.user_id)
        if login is None:
            continue
        login.full_name = "Former parent"
        login.phone = _placeholder_phone(login.id)
        login.pin_hash = None
        login.is_active = False
        users_service.revoke_all_for_user(session, login.id)
        session.execute(delete(PushSubscription).where(PushSubscription.user_id == login.id))
        session.execute(delete(Notification).where(Notification.user_id == login.id))
        deactivated += 1

    audit.record(
        session,
        school_id=student.school_id,
        actor=actor,
        action="ANONYMIZE",
        entity_type="student",
        entity_id=student.id,
        after={"logins_deactivated": deactivated, "logins_unlinked": len(links) - deactivated},
    )
    invoice_ids = list(session.scalars(select(Invoice.id).where(Invoice.student_id == student.id)))
    session.commit()
    return Anonymized(student, invoice_ids)

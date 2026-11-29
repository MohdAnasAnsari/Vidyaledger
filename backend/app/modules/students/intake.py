"""Google Form intake (brief §8.1).

The Apps Script (integrations/google-apps-script/Code.gs) POSTs JSON with:
    X-Timestamp: unix seconds
    X-Signature: hex HMAC-SHA256(key=school intake secret, msg=f"{timestamp}.{raw body}")
The timestamp is part of the signed message so a captured request can't be replayed later
with a fresh timestamp (D-050). Requests older than 5 minutes are refused.

Submissions are stored even when invalid (unknown class, bad phone): reviewers fix them.
"""

import hashlib
import hmac
import json
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.audit import Actor
from app.core.errors import AppError, NotFound, Unauthorized, ValidationFailed
from app.core.pagination import PageParams
from app.core.tenancy import set_tenant, system_scope
from app.core.validators import INDIAN_MOBILE_RE, normalize_indian_mobile
from app.modules.academics import service as academics_service
from app.modules.schools import service as schools_service
from app.modules.schools.models import School, SchoolStatus
from app.modules.students import service as students_service
from app.modules.students.models import IntakeStatus, IntakeSubmission, Student, StudentSource
from app.modules.students.schemas import IntakeApprove

MAX_SKEW_SECONDS = 300
MAX_BODY_BYTES = 64 * 1024
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%m/%d/%Y")


@dataclass(frozen=True, slots=True)
class Received:
    submission: IntakeSubmission
    created: bool


# ------------------------------------------------------------------ webhook


def signature_for(secret: str, timestamp: str, body: bytes) -> str:
    message = timestamp.encode() + b"." + body
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _verify(secret: str, timestamp: str | None, signature: str | None, body: bytes) -> None:
    if not timestamp or not signature:
        raise Unauthorized("Missing signature.", code="SIGNATURE_MISSING")
    try:
        sent_at = int(timestamp)
    except ValueError as exc:
        raise Unauthorized("Bad timestamp.", code="TIMESTAMP_INVALID") from exc
    expected = signature_for(secret, timestamp, body)
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise Unauthorized("Bad signature.", code="SIGNATURE_INVALID")
    if abs(int(clock.utcnow().timestamp()) - sent_at) > MAX_SKEW_SECONDS:
        raise Unauthorized("Request too old (replay blocked).", code="TIMESTAMP_STALE")


def _title_case(value: str) -> str:
    # Capitalise each word; Devanagari has no case and passes through unchanged.
    return " ".join(part[:1].upper() + part[1:].lower() for part in value.split())


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value.strip()[:10], fmt).date()
        except ValueError:
            continue
    return None


def _as_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [p.strip() for p in re.split(r"[,;\n]", value) if p.strip()]
    return []


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, list):
        return len(value) > 0
    return isinstance(value, str) and value.strip().lower() not in ("", "no", "false", "0")


def normalize(
    session: Session, fields: dict[str, Any]
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Clean form answers and map class/subject names to ids. Never raises for bad data:
    problems are returned as validation errors for the reviewer (brief §8.1.5)."""
    errors: list[dict[str, str]] = []

    def text(key: str, limit: int) -> str:
        value = fields.get(key)
        return " ".join(str(value).split())[:limit] if value is not None else ""

    full_name = _title_case(text("student_name", 120))
    father_name = _title_case(text("father_name", 120))
    if len(full_name) < 2:
        errors.append({"field": "full_name", "message": "Student name is missing."})
    if len(father_name) < 2:
        errors.append({"field": "father_name", "message": "Father's name is missing."})

    phones: dict[str, str | None] = {}
    for key, out_key, required in (
        ("father_phone", "father_phone", True),
        ("student_phone", "student_phone", False),
    ):
        raw = text(key, 30)
        phone = str(normalize_indian_mobile(raw)) if raw else ""
        if phone and not INDIAN_MOBILE_RE.match(phone):
            errors.append({"field": out_key, "message": f"'{raw}' is not a valid 10-digit mobile."})
            phones[out_key] = raw
        elif not phone and required:
            errors.append({"field": out_key, "message": "Father's mobile is missing."})
            phones[out_key] = None
        else:
            phones[out_key] = phone or None

    current = schools_service.current_session(session)
    class_text = text("class", 40)
    cls = (
        academics_service.resolve_class_label(session, current.id, class_text)
        if class_text
        else None
    )
    if cls is None:
        errors.append({"field": "class_id", "message": f"Unknown class '{class_text}'."})

    subject_names = _as_list(fields.get("subjects"))
    subjects, unknown = academics_service.resolve_subject_names(session, subject_names)
    for name in unknown:
        errors.append({"field": "subject_ids", "message": f"Unknown subject '{name}'."})
    if cls is not None:
        offered = academics_service.class_subject_ids(session, cls.id)
        for subject in subjects:
            if subject.id not in offered:
                errors.append(
                    {
                        "field": "subject_ids",
                        "message": f"'{subject.name}' isn't offered in {cls.label}.",
                    }
                )

    join_date = _parse_date(fields.get("join_date"))
    if join_date is None:
        errors.append({"field": "join_date", "message": "Joining date is missing or unreadable."})
    dob = _parse_date(fields.get("dob"))
    if fields.get("dob") and dob is None:
        errors.append({"field": "dob", "message": "Date of birth is unreadable."})

    consent = _truthy(fields.get("consent"))
    if not consent:
        errors.append({"field": "consent", "message": "Parent consent was not ticked."})

    normalized = {
        "full_name": full_name,
        "father_name": father_name,
        "father_phone": phones["father_phone"],
        "student_phone": phones["student_phone"],
        "class_text": class_text,
        "class_id": str(cls.id) if cls else None,
        "class_label": cls.label if cls else None,
        "subject_names": subject_names,
        "subject_ids": [str(s.id) for s in subjects],
        "join_date": join_date.isoformat() if join_date else None,
        "dob": dob.isoformat() if dob else None,
        "address": text("address", 400) or None,
        "consent": consent,
    }
    return normalized, errors


def _find_duplicates(
    session: Session, normalized: dict[str, Any], *, exclude_id: uuid.UUID | None = None
) -> list[str]:
    """Same name + father + class, or same student phone, within the current session."""
    current = schools_service.current_session(session)
    conditions = []
    if normalized.get("class_id") and normalized.get("full_name") and normalized.get("father_name"):
        conditions.append(
            (func.lower(Student.full_name) == normalized["full_name"].lower())
            & (func.lower(Student.father_name) == normalized["father_name"].lower())
            & (Student.class_id == uuid.UUID(normalized["class_id"]))
        )
    if normalized.get("student_phone") and INDIAN_MOBILE_RE.match(normalized["student_phone"]):
        conditions.append(Student.student_phone == normalized["student_phone"])
    found: list[str] = []
    if conditions:
        found += [
            f"student:{sid}"
            for sid in session.scalars(
                select(Student.id).where(
                    Student.session_id == current.id, Student.deleted_at.is_(None), or_(*conditions)
                )
            )
        ]
    # Another unreviewed submission for the same child.
    pending = session.scalars(
        select(IntakeSubmission).where(
            IntakeSubmission.status.in_([IntakeStatus.PENDING, IntakeStatus.DUPLICATE])
        )
    )
    for other in pending:
        if other.id == exclude_id:
            continue
        n = other.normalized
        same_child = (
            n.get("class_id") == normalized.get("class_id")
            and str(n.get("full_name", "")).lower() == str(normalized.get("full_name", "")).lower()
            and str(n.get("father_name", "")).lower()
            == str(normalized.get("father_name", "")).lower()
            and normalized.get("class_id")
        )
        same_phone = normalized.get("student_phone") and n.get("student_phone") == normalized.get(
            "student_phone"
        )
        if same_child or same_phone:
            found.append(f"intake:{other.id}")
    return found


def receive(
    session: Session,
    *,
    school_code: str,
    body: bytes,
    timestamp: str | None,
    signature: str | None,
) -> Received:
    if len(body) > MAX_BODY_BYTES:
        raise ValidationFailed("Payload too large.", code="PAYLOAD_TOO_LARGE")
    with system_scope(session):
        school = session.scalar(
            select(School).where(
                School.code == school_code.upper(), School.status == SchoolStatus.ACTIVE
            )
        )
    if school is None:
        raise NotFound()
    _verify(school.intake_secret, timestamp, signature, body)
    set_tenant(session, school.id)
    schools_service.ensure_enabled(session, "google_form_intake")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValidationFailed("Body must be JSON.", code="INVALID_JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("fields"), dict):
        raise ValidationFailed("Expected {external_id, fields: {...}}.", code="INVALID_PAYLOAD")
    external_id = str(payload.get("external_id") or "").strip()[:128]
    if not external_id:
        raise ValidationFailed("external_id is required.", code="INVALID_PAYLOAD")

    existing = session.scalar(
        select(IntakeSubmission).where(IntakeSubmission.external_id == external_id)
    )
    if existing is not None:
        return Received(existing, created=False)  # same form response delivered twice

    normalized, errors = normalize(session, payload["fields"])
    duplicates = _find_duplicates(session, normalized)
    now = clock.utcnow()
    submitted_at = now
    raw_submitted = payload.get("submitted_at")
    if isinstance(raw_submitted, str):
        try:
            submitted_at = datetime.fromisoformat(raw_submitted.replace("Z", "+00:00"))
        except ValueError:
            submitted_at = now
    submission = IntakeSubmission(
        school_id=school.id,
        external_id=external_id,
        raw_payload=payload,
        normalized=normalized,
        validation_errors=errors,
        duplicate_student_ids=duplicates,
        status=IntakeStatus.DUPLICATE if duplicates else IntakeStatus.PENDING,
        submitted_at=submitted_at,
        consent_given_at=submitted_at if normalized["consent"] else None,
    )
    session.add(submission)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()  # concurrent duplicate delivery
        again = session.scalar(
            select(IntakeSubmission).where(IntakeSubmission.external_id == external_id)
        )
        if again is None:
            raise
        return Received(again, created=False)
    return Received(submission, created=True)


# ------------------------------------------------------------------ review


def list_submissions(
    session: Session, params: PageParams, *, status: IntakeStatus | None
) -> tuple[list[IntakeSubmission], int]:
    stmt = select(IntakeSubmission)
    if status:
        stmt = stmt.where(IntakeSubmission.status == status)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        session.scalars(
            stmt.order_by(IntakeSubmission.created_at.desc())
            .limit(params.limit)
            .offset(params.offset)
        )
    )
    return rows, total


def get_submission(session: Session, submission_id: uuid.UUID) -> IntakeSubmission:
    row = session.scalar(select(IntakeSubmission).where(IntakeSubmission.id == submission_id))
    if row is None:
        raise NotFound("Submission not found.")
    return row


class AlreadyReviewed(AppError):
    status_code = 409
    code = "ALREADY_REVIEWED"
    message = "This submission was already reviewed."


def approve(
    session: Session, actor: Actor, submission_id: uuid.UUID, data: IntakeApprove
) -> tuple[IntakeSubmission, students_service.CreatedStudent]:
    submission = get_submission(session, submission_id)
    if submission.status not in (IntakeStatus.PENDING, IntakeStatus.DUPLICATE):
        raise AlreadyReviewed()
    consent_at = submission.consent_given_at
    if consent_at is None and data.consent_confirmed:
        consent_at = clock.utcnow()  # reviewer confirms consent obtained on paper
    created = students_service.create_student(
        session, actor, data, source=StudentSource.GOOGLE_FORM, consent_at=consent_at
    )
    submission.status = IntakeStatus.APPROVED
    submission.reviewed_by = actor.user_id
    submission.reviewed_at = clock.utcnow()
    submission.student_id = created.student.id
    submission.consent_given_at = consent_at
    audit.record(
        session,
        school_id=submission.school_id,
        actor=actor,
        action="APPROVE",
        entity_type="intake_submission",
        entity_id=submission.id,
        after={"student_id": str(created.student.id)},
    )
    session.commit()
    return submission, created


def reject(
    session: Session, actor: Actor, submission_id: uuid.UUID, reason: str
) -> IntakeSubmission:
    submission = get_submission(session, submission_id)
    if submission.status not in (IntakeStatus.PENDING, IntakeStatus.DUPLICATE):
        raise AlreadyReviewed()
    submission.status = IntakeStatus.REJECTED
    submission.reject_reason = reason
    submission.reviewed_by = actor.user_id
    submission.reviewed_at = clock.utcnow()
    audit.record(
        session,
        school_id=submission.school_id,
        actor=actor,
        action="REJECT",
        entity_type="intake_submission",
        entity_id=submission.id,
        after={"reason": reason},
    )
    session.commit()
    return submission

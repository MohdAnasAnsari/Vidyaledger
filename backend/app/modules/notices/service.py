"""Posting and reading notices/assignments/files (brief §8.9)."""

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit, clock, files
from app.core.config import get_settings
from app.core.errors import AppError, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams
from app.core.storage import StorageError, get_storage
from app.core.tenancy import current_tenant
from app.modules.academics import service as academics_service
from app.modules.academics.models import SchoolClass
from app.modules.notices.models import Audience, Notice, NoticeRecipient, NoticeTarget, NoticeType
from app.modules.notifications import service as notifications_service
from app.modules.schools import service as schools_service
from app.modules.students import service as students_service
from app.modules.students.models import Student, StudentStatus
from app.modules.users.deps import CurrentUser
from app.modules.users.models import Role, User

ALLOWED_FILE_TYPES = (files.PDF, files.PNG, files.JPEG, files.DOCX)
_TYPE_LABEL = {
    NoticeType.ASSIGNMENT: "Assignment",
    NoticeType.NOTICE: "Notice",
    NoticeType.STUDY_MATERIAL: "Study material",
}


class StorageUnavailable(AppError):
    status_code = 503
    code = "STORAGE_UNAVAILABLE"
    message = "Couldn't save the file right now. Please try again."


@dataclass(frozen=True, slots=True)
class NoticeInput:
    type: NoticeType
    title: str
    body: str
    link_url: str | None
    audience: Audience
    class_ids: list[uuid.UUID]
    student_ids: list[uuid.UUID]
    due_date: date | None


@dataclass(frozen=True, slots=True)
class Upload:
    data: bytes
    filename: str


def _safe_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "file"
    return cleaned[-120:]


def validate_file(session: Session, upload: Upload) -> files.FileType:
    max_mb = min(10, schools_service.get_settings(session).max_upload_mb)
    if len(upload.data) > max_mb * 1024 * 1024:
        raise ValidationFailed(
            f"Files can be at most {max_mb} MB.", code="FILE_TOO_LARGE", details={"max_mb": max_mb}
        )
    kind = files.detect(upload.data)
    if kind not in ALLOWED_FILE_TYPES:
        # Checked by content, not by extension: an .exe renamed to .pdf is refused (NOT-03).
        raise ValidationFailed(
            "Only PDF, JPG, PNG or DOCX files are allowed.", code="FILE_TYPE_NOT_ALLOWED"
        )
    return kind


def _recipients(
    session: Session, user: CurrentUser, data: NoticeInput
) -> tuple[list[uuid.UUID], list[SchoolClass]]:
    """Validate the audience against the author's role and return ACTIVE student ids."""
    teacher_classes = (
        academics_service.teacher_class_ids(session, user.id) if user.role is Role.TEACHER else None
    )
    if data.audience is Audience.ALL_SCHOOL:
        if user.role is not Role.HEADMASTER:
            raise Forbidden(
                "Only the headmaster can post to the whole school.", code="AUDIENCE_NOT_ALLOWED"
            )
        current = schools_service.current_session(session)
        ids = session.scalars(
            select(Student.id).where(
                Student.session_id == current.id,
                Student.status == StudentStatus.ACTIVE,
                Student.deleted_at.is_(None),
            )
        )
        return list(ids), []
    if data.audience is Audience.CLASS:
        if not data.class_ids:
            raise ValidationFailed("Choose at least one class.", code="CLASSES_REQUIRED")
        classes = [
            academics_service.get_class(session, cid) for cid in dict.fromkeys(data.class_ids)
        ]
        if teacher_classes is not None and any(c.id not in teacher_classes for c in classes):
            raise Forbidden("You can only post to your own classes.", code="NOT_YOUR_CLASS")
        ids = session.scalars(
            select(Student.id).where(
                Student.class_id.in_([c.id for c in classes]),
                Student.status == StudentStatus.ACTIVE,
                Student.deleted_at.is_(None),
            )
        )
        return list(ids), classes
    if not data.student_ids:
        raise ValidationFailed("Choose at least one student.", code="STUDENTS_REQUIRED")
    students = list(
        session.scalars(
            select(Student).where(
                Student.id.in_(set(data.student_ids)),
                Student.status == StudentStatus.ACTIVE,
                Student.deleted_at.is_(None),
            )
        )
    )
    if len(students) != len(set(data.student_ids)):
        raise NotFound("Student not found.")
    if teacher_classes is not None and any(s.class_id not in teacher_classes for s in students):
        raise Forbidden("You can only post to students of your classes.", code="NOT_YOUR_CLASS")
    return [s.id for s in students], []


def _notify(session: Session, notice: Notice, student_ids: list[uuid.UUID], *, again: bool) -> None:
    users = [
        u for ids in students_service.linked_user_ids(session, student_ids).values() for u in ids
    ]
    if not users:
        return
    prefix = "Updated: " if again else ""
    notifications_service.notify(
        session,
        users,
        type="NOTICE",
        title=f"{prefix}{_TYPE_LABEL[notice.type]}: {notice.title}",
        body=(notice.body or "").strip()[:200] or "Open to read.",
        deep_link=f"/notices/{notice.id}",
        payload={"notice_id": str(notice.id)},
    )


def create_notice(
    session: Session, user: CurrentUser, data: NoticeInput, upload: Upload | None
) -> Notice:
    student_ids, classes = _recipients(session, user, data)
    kind = validate_file(session, upload) if upload else None
    notice = Notice(
        school_id=current_tenant(session),
        author_user_id=user.id,
        type=data.type,
        title=data.title.strip(),
        body=data.body.strip(),
        link_url=data.link_url,
        audience=data.audience,
        due_date=data.due_date,
        created_by=user.id,
    )
    session.add(notice)
    session.flush()
    if upload and kind:
        key = f"schools/{notice.school_id}/notices/{notice.id}/{_safe_name(upload.filename)}"
        try:
            get_storage().put(get_settings().s3_bucket_notices, key, upload.data, kind.mime)
        except StorageError as exc:
            session.rollback()
            raise StorageUnavailable() from exc
        notice.file_storage_key = key
        notice.file_name = upload.filename[:200]
        notice.file_mime = kind.mime
        notice.file_size = len(upload.data)
    for cls in classes:
        session.add(NoticeTarget(school_id=notice.school_id, notice_id=notice.id, class_id=cls.id))
    if data.audience is Audience.STUDENTS:
        for sid in student_ids:
            session.add(
                NoticeTarget(school_id=notice.school_id, notice_id=notice.id, student_id=sid)
            )
    for sid in dict.fromkeys(student_ids):
        session.add(
            NoticeRecipient(school_id=notice.school_id, notice_id=notice.id, student_id=sid)
        )
    session.flush()
    _notify(session, notice, student_ids, again=False)
    audit.record(
        session,
        school_id=notice.school_id,
        actor=user.actor,
        action="CREATE",
        entity_type="notice",
        entity_id=notice.id,
        after={
            "type": notice.type.value,
            "title": notice.title,
            "audience": notice.audience.value,
            "recipients": len(student_ids),
            "file": notice.file_name,
        },
    )
    session.commit()
    return notice


# ------------------------------------------------------------------ access


def _get(session: Session, notice_id: uuid.UUID) -> Notice:
    notice = session.scalar(
        select(Notice).where(Notice.id == notice_id, Notice.deleted_at.is_(None))
    )
    if notice is None:
        raise NotFound("Notice not found.")
    return notice


def visible_student_ids(session: Session, user: CurrentUser, notice: Notice) -> list[uuid.UUID]:
    """For a student login: which of their children received this notice."""
    linked = [s.id for s in students_service.linked_students(session, user.id)]
    if not linked:
        return []
    return list(
        session.scalars(
            select(NoticeRecipient.student_id).where(
                NoticeRecipient.notice_id == notice.id, NoticeRecipient.student_id.in_(linked)
            )
        )
    )


def get_for_user(session: Session, user: CurrentUser, notice_id: uuid.UUID) -> Notice:
    notice = _get(session, notice_id)
    if user.role is Role.STUDENT:
        if not visible_student_ids(session, user, notice):
            raise NotFound("Notice not found.")
    elif user.role is Role.TEACHER and notice.author_user_id != user.id:
        raise NotFound("Notice not found.")
    return notice


def _ensure_editor(user: CurrentUser, notice: Notice) -> None:
    if user.role is not Role.HEADMASTER and notice.author_user_id != user.id:
        raise NotFound("Notice not found.")


# ------------------------------------------------------------------ feeds


@dataclass(frozen=True, slots=True)
class FeedItem:
    notice: Notice
    author_name: str
    read_at: datetime | None
    student_id: uuid.UUID | None
    recipient_count: int
    read_count: int


def feed_for_student(
    session: Session, user: CurrentUser, params: PageParams, student_id: uuid.UUID | None
) -> tuple[list[FeedItem], int, int]:
    linked = [s.id for s in students_service.linked_students(session, user.id)]
    targets = [student_id] if student_id else linked
    if student_id and student_id not in linked:
        raise NotFound("Student not found.")
    if not targets:
        return [], 0, 0
    base = (
        select(Notice, NoticeRecipient.read_at, NoticeRecipient.student_id, User.full_name)
        .join(NoticeRecipient, NoticeRecipient.notice_id == Notice.id)
        .join(User, User.id == Notice.author_user_id)
        .where(NoticeRecipient.student_id.in_(targets), Notice.deleted_at.is_(None))
    )
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    unread = (
        session.scalar(
            select(func.count()).select_from(
                base.where(NoticeRecipient.read_at.is_(None)).subquery()
            )
        )
        or 0
    )
    rows = session.execute(
        base.order_by(Notice.created_at.desc()).limit(params.limit).offset(params.offset)
    ).tuples()
    items = [FeedItem(n, author, read_at, sid, 0, 0) for n, read_at, sid, author in rows]
    return items, total, unread


def _counts(session: Session, notice_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    if not notice_ids:
        return {}
    rows = session.execute(
        select(
            NoticeRecipient.notice_id,
            func.count(),
            func.count(NoticeRecipient.read_at),
        )
        .where(NoticeRecipient.notice_id.in_(notice_ids))
        .group_by(NoticeRecipient.notice_id)
    ).tuples()
    return {nid: (int(total), int(read)) for nid, total, read in rows}


def feed_for_staff(
    session: Session, user: CurrentUser, params: PageParams
) -> tuple[list[FeedItem], int]:
    stmt = (
        select(Notice, User.full_name)
        .join(User, User.id == Notice.author_user_id)
        .where(Notice.deleted_at.is_(None))
    )
    if user.role is Role.TEACHER:
        stmt = stmt.where(Notice.author_user_id == user.id)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        session.execute(
            stmt.order_by(Notice.created_at.desc()).limit(params.limit).offset(params.offset)
        ).tuples()
    )
    counts = _counts(session, [n.id for n, _ in rows])
    return [FeedItem(n, author, None, None, *counts.get(n.id, (0, 0))) for n, author in rows], total


def detail_counts(session: Session, notice: Notice) -> tuple[int, int]:
    return _counts(session, [notice.id]).get(notice.id, (0, 0))


def target_labels(session: Session, notice: Notice) -> list[str]:
    labels: list[str] = []
    for target in session.scalars(select(NoticeTarget).where(NoticeTarget.notice_id == notice.id)):
        if target.class_id:
            labels.append(academics_service.get_class(session, target.class_id).label)
        elif target.student_id:
            labels.append(students_service.get_student(session, target.student_id).full_name)
    if notice.audience is Audience.ALL_SCHOOL:
        labels.append("Whole school")
    return labels


# ------------------------------------------------------------------ changes


def mark_read(
    session: Session, user: CurrentUser, notice_id: uuid.UUID, student_id: uuid.UUID | None
) -> datetime:
    notice = get_for_user(session, user, notice_id)
    visible = visible_student_ids(session, user, notice)
    targets = [student_id] if student_id else visible
    if student_id and student_id not in visible:
        raise NotFound("Notice not found.")
    now = clock.utcnow()
    for recipient in session.scalars(
        select(NoticeRecipient).where(
            NoticeRecipient.notice_id == notice.id,
            NoticeRecipient.student_id.in_(targets),
            NoticeRecipient.read_at.is_(None),
        )
    ):
        recipient.read_at = now
    session.commit()
    return now


def update_notice(
    session: Session,
    user: CurrentUser,
    notice_id: uuid.UUID,
    changes: dict[str, object],
    *,
    notify_again: bool,
) -> Notice:
    notice = _get(session, notice_id)
    _ensure_editor(user, notice)
    before = audit.snapshot(notice, "title", "body", "link_url", "due_date")
    for key, value in changes.items():
        setattr(notice, key, value)
    notice.updated_by = user.id
    after = audit.snapshot(notice, "title", "body", "link_url", "due_date")
    diff = audit.changed_fields(before, after)
    if diff["after"]:
        audit.record(
            session,
            school_id=notice.school_id,
            actor=user.actor,
            action="UPDATE",
            entity_type="notice",
            entity_id=notice.id,
            before=diff["before"],
            after=diff["after"],
        )
    if notify_again:
        recipients = list(
            session.scalars(
                select(NoticeRecipient.student_id).where(NoticeRecipient.notice_id == notice.id)
            )
        )
        _notify(session, notice, recipients, again=True)
    session.commit()
    return notice


def delete_notice(session: Session, user: CurrentUser, notice_id: uuid.UUID) -> None:
    notice = _get(session, notice_id)
    _ensure_editor(user, notice)
    notice.deleted_at = clock.utcnow()
    notice.updated_by = user.id
    audit.record(
        session,
        school_id=notice.school_id,
        actor=user.actor,
        action="DELETE",
        entity_type="notice",
        entity_id=notice.id,
        before={"title": notice.title},
    )
    session.commit()


def file_link(
    session: Session, user: CurrentUser, notice_id: uuid.UUID, *, download: bool
) -> tuple[str, str]:
    notice = get_for_user(session, user, notice_id)
    if not notice.file_storage_key:
        raise NotFound("This notice has no file.")
    url = get_storage().signed_url(
        get_settings().s3_bucket_notices,
        notice.file_storage_key,
        filename=notice.file_name or "file",
        download=download,
        content_type=notice.file_mime,
    )
    return url, notice.file_name or "file"

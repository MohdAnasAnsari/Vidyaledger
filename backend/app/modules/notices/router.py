import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.db import DbSession
from app.core.errors import Forbidden
from app.core.pagination import Paging
from app.core.storage import SIGNED_URL_SECONDS
from app.modules.notices import service
from app.modules.notices.models import Audience, Notice, NoticeType
from app.modules.notifications import service as notifications_service
from app.modules.students import service as students_service
from app.modules.users.deps import AuthUser, CurrentUser, StaffUser, require_feature
from app.modules.users.models import Role

router = APIRouter(tags=["notices"], dependencies=[Depends(require_feature("notices"))])

MAX_FILE_BYTES = 10 * 1024 * 1024


class NoticeOut(BaseModel):
    id: uuid.UUID
    type: NoticeType
    title: str
    body: str
    link_url: str | None
    has_file: bool
    file_name: str | None
    file_size: int | None
    audience: Audience
    due_date: date | None
    author_name: str
    created_at: datetime
    updated_at: datetime
    # Student view
    read_at: datetime | None = None
    student_id: uuid.UUID | None = None
    # Staff view
    targets: list[str] = Field(default_factory=list)
    recipient_count: int = 0
    read_count: int = 0


class FeedOut(BaseModel):
    items: list[NoticeOut]
    page: int
    limit: int
    total: int
    unread: int


class NoticePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    body: Annotated[str, Field(max_length=5000)] | None = None
    link_url: Annotated[str, Field(pattern=r"^https://", max_length=500)] | None = None
    due_date: date | None = None
    notify_again: bool = False


class ReadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: uuid.UUID | None = None


class FileLinkOut(BaseModel):
    url: str
    expires_in: int
    file_name: str


def _out(item: service.FeedItem, targets: list[str] | None = None) -> NoticeOut:
    n: Notice = item.notice
    return NoticeOut(
        id=n.id,
        type=n.type,
        title=n.title,
        body=n.body,
        link_url=n.link_url,
        has_file=n.file_storage_key is not None,
        file_name=n.file_name,
        file_size=n.file_size,
        audience=n.audience,
        due_date=n.due_date,
        author_name=item.author_name,
        created_at=n.created_at,
        updated_at=n.updated_at,
        read_at=item.read_at,
        student_id=item.student_id,
        targets=targets or [],
        recipient_count=item.recipient_count,
        read_count=item.read_count,
    )


def _detail(session: DbSession, user: CurrentUser, notice: Notice) -> NoticeOut:
    author = students_service.creator_name(session, notice.author_user_id) or ""
    if user.role is Role.STUDENT:
        visible = service.visible_student_ids(session, user, notice)
        return _out(service.FeedItem(notice, author, None, visible[0] if visible else None, 0, 0))
    total, read = service.detail_counts(session, notice)
    return _out(
        service.FeedItem(notice, author, None, None, total, read),
        targets=service.target_labels(session, notice),
    )


@router.post("/notices", status_code=status.HTTP_201_CREATED)
def create_notice(
    user: StaffUser,
    session: DbSession,
    background: BackgroundTasks,
    type: Annotated[NoticeType, Form()],
    title: Annotated[str, Form(min_length=1, max_length=160)],
    audience: Annotated[Audience, Form()],
    body: Annotated[str, Form(max_length=5000)] = "",
    link_url: Annotated[str | None, Form(pattern=r"^https://", max_length=500)] = None,
    class_ids: Annotated[list[uuid.UUID] | None, Form()] = None,
    student_ids: Annotated[list[uuid.UUID] | None, Form()] = None,
    due_date: Annotated[date | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
) -> NoticeOut:
    """Multipart form. Teachers: their assigned classes (or students in them). HM: any class,
    any students, or the whole school. Optional file: PDF/JPG/PNG/DOCX up to 10 MB."""
    upload = None
    if file is not None and file.filename:
        data = file.file.read(MAX_FILE_BYTES + 1)
        upload = service.Upload(data=data, filename=file.filename)
    notice = service.create_notice(
        session,
        user,
        service.NoticeInput(
            type=type,
            title=title,
            body=body,
            link_url=link_url,
            audience=audience,
            class_ids=class_ids or [],
            student_ids=student_ids or [],
            due_date=due_date,
        ),
        upload,
    )
    background.add_task(notifications_service.drain_in_background, notice.school_id)
    out = _detail(session, user, notice)
    session.close()
    return out


@router.get("/notices")
def list_notices(
    user: AuthUser, session: DbSession, paging: Paging, student_id: uuid.UUID | None = None
) -> FeedOut:
    """Students: notices sent to their (selected) child, newest first, with read state.
    Staff: teachers see their own posts, the HM sees all, with read counts."""
    if user.role is Role.STUDENT:
        items, total, unread = service.feed_for_student(session, user, paging, student_id)
    else:
        items, total = service.feed_for_staff(session, user, paging)
        unread = 0
    return FeedOut(
        items=[_out(i) for i in items],
        page=paging.page,
        limit=paging.limit,
        total=total,
        unread=unread,
    )


@router.get("/notices/{notice_id}")
def get_notice(notice_id: uuid.UUID, user: AuthUser, session: DbSession) -> NoticeOut:
    return _detail(session, user, service.get_for_user(session, user, notice_id))


@router.patch("/notices/{notice_id}")
def update_notice(
    notice_id: uuid.UUID,
    data: NoticePatch,
    user: StaffUser,
    session: DbSession,
    background: BackgroundTasks,
) -> NoticeOut:
    changes = data.model_dump(exclude_unset=True, exclude={"notify_again"})
    notice = service.update_notice(
        session, user, notice_id, changes, notify_again=data.notify_again
    )
    if data.notify_again:
        background.add_task(notifications_service.drain_in_background, notice.school_id)
    return _detail(session, user, notice)


@router.delete("/notices/{notice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_notice(notice_id: uuid.UUID, user: StaffUser, session: DbSession) -> None:
    service.delete_notice(session, user, notice_id)


@router.post("/notices/{notice_id}/read")
def mark_read(
    notice_id: uuid.UUID, data: ReadIn, user: AuthUser, session: DbSession
) -> dict[str, datetime]:
    if user.role is not Role.STUDENT:
        raise Forbidden()
    return {"read_at": service.mark_read(session, user, notice_id, data.student_id)}


@router.get("/notices/{notice_id}/file-link")
def file_link(
    notice_id: uuid.UUID, user: AuthUser, session: DbSession, download: bool = False
) -> FileLinkOut:
    url, name = service.file_link(session, user, notice_id, download=download)
    return FileLinkOut(url=url, expires_in=SIGNED_URL_SECONDS, file_name=name)

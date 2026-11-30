import uuid
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import DbSession
from app.core.pagination import Page, Paging
from app.core.ratelimit import limit_auth_requests
from app.core.tenancy import set_tenant
from app.modules.schools import service as schools_service
from app.modules.schools.schemas import SchoolBrief
from app.modules.users import service
from app.modules.users.deps import CurrentUser, HeadmasterUser, PendingUser
from app.modules.users.me_extensions import linked_students
from app.modules.users.models import User
from app.modules.users.schemas import (
    ChangeSecretIn,
    ChooseSchoolOut,
    LoginIn,
    MeOut,
    TeacherCreatedOut,
    TeacherIn,
    TeacherOut,
    TeacherPatch,
    TokenOut,
)

REFRESH_COOKIE = "vl_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"

auth_router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(limit_auth_requests)])
me_router = APIRouter(tags=["auth"])
teachers_router = APIRouter(prefix="/teachers", tags=["teachers"])

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


def _client(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    return (request.headers.get("user-agent") or "")[:300] or None, ip


def _set_refresh_cookie(response: Response, raw: str) -> None:
    settings = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        raw,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)


def build_me(session: Session, user: User | CurrentUser) -> MeOut:
    """Profile + school + flags + linked students (for student logins)."""
    school = schools_service.get_school(session, user.school_id)
    return MeOut(
        id=user.id,
        role=user.role,
        full_name=user.full_name,
        phone=user.phone,
        must_change_secret=user.must_change_secret,
        school=SchoolBrief.model_validate(school),
        school_logo=schools_service.logo_version(schools_service.get_settings(session).logo_path),
        feature_flags=schools_service.get_flags(session),
        students=linked_students(session, user.id, user.role),
    )


def _token_out(session: Session, issued: service.IssuedSession, response: Response) -> TokenOut:
    _set_refresh_cookie(response, issued.refresh_token)
    set_tenant(session, issued.user.school_id)
    me = build_me(session, issued.user)
    return TokenOut(access_token=issued.access_token, expires_in=issued.expires_in, user=me)


@auth_router.post("/login", response_model=TokenOut | ChooseSchoolOut)
def login(
    data: LoginIn, request: Request, response: Response, session: DbSession
) -> TokenOut | ChooseSchoolOut:
    user_agent, ip = _client(request)
    result = service.login(
        session,
        kind=data.kind,
        phone=data.phone,
        secret=data.secret,
        school_code=data.school_code,
        user_agent=user_agent,
        ip=ip,
    )
    if isinstance(result, list):
        return ChooseSchoolOut(schools=[SchoolBrief.model_validate(s) for s in result])
    return _token_out(session, result, response)


@auth_router.post("/refresh")
def refresh(
    request: Request, response: Response, session: DbSession, vl_refresh: RefreshCookie = None
) -> TokenOut:
    user_agent, ip = _client(request)
    try:
        issued = service.refresh(session, vl_refresh, user_agent=user_agent, ip=ip)
    except Exception:
        _clear_refresh_cookie(response)
        raise
    return _token_out(session, issued, response)


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, session: DbSession, vl_refresh: RefreshCookie = None) -> None:
    service.logout(session, vl_refresh)
    _clear_refresh_cookie(response)


@auth_router.post("/change-secret")
def change_secret(
    data: ChangeSecretIn,
    user: PendingUser,
    request: Request,
    response: Response,
    session: DbSession,
) -> TokenOut:
    user_agent, ip = _client(request)
    issued = service.change_secret(
        session,
        user.id,
        current_secret=data.current_secret,
        new_secret=data.new_secret,
        user_agent=user_agent,
        ip=ip,
    )
    return _token_out(session, issued, response)


@me_router.get("/me")
def me(user: PendingUser, session: DbSession) -> MeOut:
    return build_me(session, user)


# ------------------------------------------------------------------ teachers (HM only)


@teachers_router.get("")
def list_teachers(
    _: HeadmasterUser,
    session: DbSession,
    paging: Paging,
    search: Annotated[str | None, Query(max_length=60)] = None,
    active: bool | None = None,
) -> Page[TeacherOut]:
    rows, total = service.list_teachers(session, paging, search=search, active=active)
    return Page(
        items=[TeacherOut.model_validate(r) for r in rows],
        page=paging.page,
        limit=paging.limit,
        total=total,
    )


@teachers_router.post("", status_code=status.HTTP_201_CREATED)
def create_teacher(data: TeacherIn, user: HeadmasterUser, session: DbSession) -> TeacherCreatedOut:
    teacher, temporary = service.create_teacher(
        session, user.actor, full_name=data.full_name, phone=data.phone, password=data.password
    )
    return TeacherCreatedOut(
        **TeacherOut.model_validate(teacher).model_dump(), temporary_password=temporary
    )


@teachers_router.get("/{teacher_id}")
def get_teacher(teacher_id: uuid.UUID, _: HeadmasterUser, session: DbSession) -> TeacherOut:
    return TeacherOut.model_validate(service.get_teacher(session, teacher_id))


@teachers_router.patch("/{teacher_id}")
def update_teacher(
    teacher_id: uuid.UUID, data: TeacherPatch, user: HeadmasterUser, session: DbSession
) -> TeacherOut:
    teacher = service.update_teacher(
        session,
        user.actor,
        teacher_id,
        full_name=data.full_name,
        phone=data.phone,
        is_active=data.is_active,
    )
    return TeacherOut.model_validate(teacher)


@teachers_router.post("/{teacher_id}/reset-password")
def reset_teacher_password(
    teacher_id: uuid.UUID, user: HeadmasterUser, session: DbSession
) -> TeacherCreatedOut:
    teacher, temporary = service.reset_teacher_password(session, user.actor, teacher_id)
    return TeacherCreatedOut(
        **TeacherOut.model_validate(teacher).model_dump(), temporary_password=temporary
    )

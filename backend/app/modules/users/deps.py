"""FastAPI dependencies for authentication, roles and feature flags.

The authenticated user's school is put on the DB session here, so every tenant query in
the request is scoped to it (app.core.tenancy). Request input never chooses the school.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from app.core.audit import Actor
from app.core.db import DbSession
from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_access_token
from app.core.tenancy import set_tenant, system_scope
from app.modules.schools import service as schools_service
from app.modules.schools.models import School, SchoolStatus
from app.modules.users.models import Role, User
from app.modules.users.service import SecretChangeRequired

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class CurrentUser:
    id: uuid.UUID
    school_id: uuid.UUID
    role: Role
    full_name: str
    phone: str
    must_change_secret: bool

    @property
    def actor(self) -> Actor:
        return Actor(user_id=self.id, role=self.role.value)

    @property
    def is_headmaster(self) -> bool:
        return self.role is Role.HEADMASTER

    @property
    def is_staff(self) -> bool:
        return self.role in (Role.TEACHER, Role.HEADMASTER)


def get_current_user_allow_pending(
    session: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    """Authenticated user, even if they still must change their PIN/password."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise Unauthorized()
    claims = decode_access_token(credentials.credentials)
    with system_scope(session):
        user = session.scalar(select(User).where(User.id == claims.user_id))
        school = session.get(School, user.school_id) if user else None
    if (
        user is None
        or user.deleted_at is not None
        or not user.is_active
        or school is None
        or school.status is not SchoolStatus.ACTIVE
    ):
        # Deactivation takes effect on the very next request (brief §7, AUTH-07).
        raise Unauthorized("Your account is not active.", code="ACCOUNT_INACTIVE")
    set_tenant(session, user.school_id)
    return CurrentUser(
        id=user.id,
        school_id=user.school_id,
        role=user.role,
        full_name=user.full_name,
        phone=user.phone,
        must_change_secret=user.must_change_secret,
    )


PendingUser = Annotated[CurrentUser, Depends(get_current_user_allow_pending)]


def get_current_user(user: PendingUser) -> CurrentUser:
    if user.must_change_secret:
        raise SecretChangeRequired()  # AUTH-02: nothing else works until the secret changes
    return user


AuthUser = Annotated[CurrentUser, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[[CurrentUser], CurrentUser]:
    allowed = frozenset(roles)

    def dependency(user: AuthUser) -> CurrentUser:
        if user.role not in allowed:
            raise Forbidden()
        return user

    return dependency


HeadmasterUser = Annotated[CurrentUser, Depends(require_roles(Role.HEADMASTER))]
StaffUser = Annotated[CurrentUser, Depends(require_roles(Role.TEACHER, Role.HEADMASTER))]
TeacherOnlyUser = Annotated[CurrentUser, Depends(require_roles(Role.TEACHER))]
FamilyUser = Annotated[CurrentUser, Depends(require_roles(Role.STUDENT))]


def require_feature(key: str) -> Callable[[DbSession, CurrentUser], None]:
    """403 FEATURE_DISABLED when the school turned the feature off (brief §4)."""

    def dependency(session: DbSession, user: AuthUser) -> None:
        del user  # ensures auth (and tenant scope) runs first
        schools_service.ensure_enabled(session, key)

    return dependency

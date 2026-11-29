"""Authentication and account rules (brief §7) and teacher management (brief §6)."""

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.audit import Actor
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound, Unauthorized, ValidationFailed
from app.core.logging import mask_phone
from app.core.pagination import PageParams, paginate
from app.core.search import ESCAPE, contains_pattern
from app.core.security import (
    create_access_token,
    generate_pin,
    generate_temp_password,
    hash_secret,
    hash_token,
    new_refresh_token,
    verify_secret,
)
from app.core.tenancy import current_tenant, system_scope
from app.core.validators import INDIAN_MOBILE_RE
from app.modules.schools.models import School, SchoolStatus
from app.modules.users.models import RefreshToken, Role, User
from app.modules.users.schemas import LoginKind

logger = logging.getLogger(__name__)

# A rotated token presented again within this window is treated as a concurrent refresh
# from another tab (benign), not as theft.
REFRESH_RACE_GRACE = timedelta(seconds=10)

_TEACHER_FIELDS = ("full_name", "phone", "is_active", "role")


class AccountLocked(AppError):
    status_code = 423
    code = "ACCOUNT_LOCKED"
    message = "Too many wrong attempts. Please try again later."


class SecretChangeRequired(AppError):
    status_code = 403
    code = "SECRET_CHANGE_REQUIRED"
    message = "Please set a new PIN/password before continuing."


@dataclass(frozen=True, slots=True)
class IssuedSession:
    user: User
    access_token: str
    expires_in: int
    refresh_token: str


# ------------------------------------------------------------------ login


def _roles_for(kind: LoginKind) -> tuple[Role, ...]:
    return (Role.STUDENT,) if kind == "student" else (Role.TEACHER, Role.HEADMASTER)


def authenticate(
    session: Session,
    *,
    kind: LoginKind,
    phone: str,
    secret: str,
    school_code: str | None,
) -> User | list[School]:
    """Return the user, or the list of schools to choose from when the same phone + secret
    is valid in several schools. Wrong secrets count towards a per-(school, phone) lock."""
    settings = get_settings()
    now = clock.utcnow()
    with system_scope(session):
        stmt = (
            select(User, School)
            .join(School, School.id == User.school_id)
            .where(
                User.phone == phone,
                User.role.in_(_roles_for(kind)),
                User.deleted_at.is_(None),
                School.status == SchoolStatus.ACTIVE,
            )
        )
        if school_code:
            stmt = stmt.where(School.code == school_code)
        candidates = list(session.execute(stmt).tuples())

        if not candidates:
            verify_secret(None, secret)  # same cost as a real check: no user enumeration
            raise Unauthorized("Wrong mobile number or PIN/password.", code="INVALID_CREDENTIALS")

        locked = [u for u, _ in candidates if u.locked_until and u.locked_until > now]
        unlocked = [(u, s) for u, s in candidates if u not in locked]
        matched = [(u, s) for u, s in unlocked if verify_secret(u.secret_hash, secret)]

        if not matched:
            for user, _ in unlocked:
                user.failed_attempts += 1
                if user.failed_attempts >= settings.login_max_failures:
                    user.locked_until = now + timedelta(minutes=settings.login_lock_minutes)
                    user.failed_attempts = 0
                    logger.warning("Login locked for %s", mask_phone(user.phone))
            session.commit()
            if locked or any(u.locked_until and u.locked_until > now for u, _ in unlocked):
                raise AccountLocked(
                    f"Too many wrong attempts. Try again in {settings.login_lock_minutes} minutes.",
                    details={"retry_after_minutes": settings.login_lock_minutes},
                )
            raise Unauthorized("Wrong mobile number or PIN/password.", code="INVALID_CREDENTIALS")

        active = [(u, s) for u, s in matched if u.is_active]
        if not active:
            raise Unauthorized(
                "Your account is deactivated. Please contact the headmaster.",
                code="ACCOUNT_INACTIVE",
            )
        if len({s.id for _, s in active}) > 1:
            return [s for _, s in active]

        user = active[0][0]
        user.failed_attempts = 0
        user.locked_until = None
        user.last_login_at = now
        return user


def login(
    session: Session,
    *,
    kind: LoginKind,
    phone: str,
    secret: str,
    school_code: str | None,
    user_agent: str | None,
    ip: str | None,
) -> IssuedSession | list[School]:
    with system_scope(session):
        result = authenticate(
            session, kind=kind, phone=phone, secret=secret, school_code=school_code
        )
        if isinstance(result, list):
            return result
        issued = issue_session(session, result, user_agent=user_agent, ip=ip)
        session.commit()
        return issued


def issue_session(
    session: Session,
    user: User,
    *,
    family_id: uuid.UUID | None = None,
    user_agent: str | None = None,
    ip: str | None = None,
) -> IssuedSession:
    """Create an access token + a new refresh token row. Caller commits."""
    settings = get_settings()
    raw, token_hash = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id or uuid.uuid4(),
            token_hash=token_hash,
            expires_at=clock.utcnow() + timedelta(days=settings.refresh_token_days),
            user_agent=user_agent,
            ip=ip,
        )
    )
    access, expires_in = create_access_token(
        user_id=user.id, school_id=user.school_id, role=user.role.value
    )
    return IssuedSession(user=user, access_token=access, expires_in=expires_in, refresh_token=raw)


def _revoke_family(session: Session, family_id: uuid.UUID) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=clock.utcnow())
    )


def revoke_all_for_user(session: Session, user_id: uuid.UUID) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=clock.utcnow())
    )


def refresh(
    session: Session, raw_token: str | None, *, user_agent: str | None, ip: str | None
) -> IssuedSession:
    if not raw_token:
        raise Unauthorized(code="REFRESH_MISSING")
    now = clock.utcnow()
    with system_scope(session):
        token = session.scalar(
            select(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(raw_token))
            .with_for_update()
        )
        if token is None:
            raise Unauthorized(code="REFRESH_INVALID")
        if token.revoked_at is not None:
            if token.replaced_by_id is not None and now - token.revoked_at < REFRESH_RACE_GRACE:
                raise Unauthorized("Session refreshed in another tab.", code="REFRESH_RACE")
            _revoke_family(session, token.family_id)
            session.commit()
            logger.warning("Refresh token reuse detected; family revoked")
            raise Unauthorized(code="REFRESH_REUSED")
        if token.expires_at <= now:
            raise Unauthorized("Your session expired.", code="REFRESH_EXPIRED")
        user = session.scalar(select(User).where(User.id == token.user_id))
        school = session.get(School, user.school_id) if user else None
        if (
            user is None
            or not user.is_active
            or user.deleted_at is not None
            or school is None
            or school.status is not SchoolStatus.ACTIVE
        ):
            _revoke_family(session, token.family_id)
            session.commit()
            raise Unauthorized(code="ACCOUNT_INACTIVE")
        issued = issue_session(
            session, user, family_id=token.family_id, user_agent=user_agent, ip=ip
        )
        session.flush()
        new_row = session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(issued.refresh_token))
        )
        token.revoked_at = now
        token.replaced_by_id = new_row.id if new_row else None
        session.commit()
        return issued


def logout(session: Session, raw_token: str | None) -> None:
    if not raw_token:
        return
    with system_scope(session):
        token = session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token))
        )
        if token is not None:
            _revoke_family(session, token.family_id)
            session.commit()


def validate_new_secret(role: Role, new_secret: str) -> None:
    if role is Role.STUDENT:
        if len(new_secret) != 6 or not new_secret.isdigit():
            raise ValidationFailed("PIN must be exactly 6 digits.", code="PIN_INVALID")
        if len(set(new_secret)) == 1 or new_secret in ("123456", "654321"):
            raise ValidationFailed("Choose a less obvious PIN.", code="PIN_TOO_SIMPLE")
    elif len(new_secret) < 8:
        raise ValidationFailed("Password must be at least 8 characters.", code="PASSWORD_TOO_SHORT")


def change_secret(
    session: Session,
    user_id: uuid.UUID,
    *,
    current_secret: str,
    new_secret: str,
    user_agent: str | None,
    ip: str | None,
) -> IssuedSession:
    user = get_user(session, user_id)
    if not verify_secret(user.secret_hash, current_secret):
        # 422, not 401: a wrong *current* secret must not look like an expired session.
        raise ValidationFailed("Current PIN/password is wrong.", code="CURRENT_SECRET_WRONG")
    validate_new_secret(user.role, new_secret)
    if new_secret == current_secret:
        raise ValidationFailed("New PIN/password must be different.", code="SECRET_UNCHANGED")
    new_hash = hash_secret(new_secret)
    if user.role is Role.STUDENT:
        user.pin_hash = new_hash
    else:
        user.password_hash = new_hash
    user.must_change_secret = False
    user.updated_by = user.id
    revoke_all_for_user(session, user.id)
    audit.record(
        session,
        school_id=user.school_id,
        actor=Actor(user.id, user.role.value),
        action="CHANGE_SECRET",
        entity_type="user",
        entity_id=user.id,
    )
    issued = issue_session(session, user, user_agent=user_agent, ip=ip)
    session.commit()
    return issued


# ------------------------------------------------------------------ users


def get_user(session: Session, user_id: uuid.UUID) -> User:
    user = session.scalar(select(User).where(User.id == user_id, User.deleted_at.is_(None)))
    if user is None:
        raise NotFound()
    return user


def create_user(
    session: Session,
    actor: Actor,
    *,
    role: Role,
    full_name: str,
    phone: str,
    password: str | None = None,
) -> tuple[User, str]:
    """Create a staff user with a one-time password (generated unless given)."""
    if role is Role.STUDENT:
        raise ValueError("Student logins are created by the students module")
    if not INDIAN_MOBILE_RE.match(phone):
        raise ValidationFailed("Enter a valid 10-digit Indian mobile number.", code="PHONE_INVALID")
    temporary = password or generate_temp_password()
    user = User(
        school_id=current_tenant(session),
        role=role,
        full_name=full_name,
        phone=phone,
        password_hash=hash_secret(temporary),
        must_change_secret=True,
        created_by=actor.user_id,
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict(
            "Someone with this mobile number already has this role.", code="PHONE_TAKEN"
        ) from exc
    audit.record(
        session,
        school_id=user.school_id,
        actor=actor,
        action="CREATE",
        entity_type="user",
        entity_id=user.id,
        after=audit.snapshot(user, *_TEACHER_FIELDS),
    )
    return user, temporary


def ensure_student_login(
    session: Session, actor: Actor, *, phone: str, full_name: str
) -> tuple[User, str | None]:
    """Return the student login for `phone`, creating it with a one-time PIN if missing.
    The PIN is returned only when a new login was created."""
    user = session.scalar(
        select(User).where(
            User.phone == phone, User.role == Role.STUDENT, User.deleted_at.is_(None)
        )
    )
    if user is not None:
        return user, None
    pin = generate_pin()
    user = User(
        school_id=current_tenant(session),
        role=Role.STUDENT,
        full_name=full_name,
        phone=phone,
        pin_hash=hash_secret(pin),
        must_change_secret=True,
        created_by=actor.user_id,
    )
    session.add(user)
    session.flush()
    audit.record(
        session,
        school_id=user.school_id,
        actor=actor,
        action="CREATE",
        entity_type="user",
        entity_id=user.id,
        after=audit.snapshot(user, "full_name", "phone", "role"),
    )
    return user, pin


def reset_student_pin(session: Session, actor: Actor, user: User) -> str:
    pin = generate_pin()
    user.pin_hash = hash_secret(pin)
    user.must_change_secret = True
    user.failed_attempts = 0
    user.locked_until = None
    user.updated_by = actor.user_id
    revoke_all_for_user(session, user.id)
    audit.record(
        session,
        school_id=user.school_id,
        actor=actor,
        action="RESET_PIN",
        entity_type="user",
        entity_id=user.id,
    )
    return pin


# ------------------------------------------------------------------ teachers


def _get_teacher(session: Session, teacher_id: uuid.UUID) -> User:
    teacher = session.scalar(
        select(User).where(
            User.id == teacher_id, User.role == Role.TEACHER, User.deleted_at.is_(None)
        )
    )
    if teacher is None:
        raise NotFound("Teacher not found.")
    return teacher


def list_teachers(
    session: Session, params: PageParams, *, search: str | None, active: bool | None
) -> tuple[list[User], int]:
    stmt = select(User).where(User.role == Role.TEACHER, User.deleted_at.is_(None))
    if search:
        like = contains_pattern(search)
        stmt = stmt.where(
            or_(User.full_name.ilike(like, escape=ESCAPE), User.phone.like(like, escape=ESCAPE))
        )
    if active is not None:
        stmt = stmt.where(User.is_active.is_(active))
    return paginate(session, stmt.order_by(User.full_name), params)


def get_teacher(session: Session, teacher_id: uuid.UUID) -> User:
    return _get_teacher(session, teacher_id)


def create_teacher(
    session: Session, actor: Actor, *, full_name: str, phone: str, password: str | None
) -> tuple[User, str]:
    user, temporary = create_user(
        session, actor, role=Role.TEACHER, full_name=full_name, phone=phone, password=password
    )
    session.commit()
    return user, temporary


def update_teacher(
    session: Session,
    actor: Actor,
    teacher_id: uuid.UUID,
    *,
    full_name: str | None,
    phone: str | None,
    is_active: bool | None,
) -> User:
    teacher = _get_teacher(session, teacher_id)
    before = audit.snapshot(teacher, *_TEACHER_FIELDS)
    if full_name is not None:
        teacher.full_name = full_name
    if phone is not None:
        teacher.phone = phone
    if is_active is not None and is_active != teacher.is_active:
        teacher.is_active = is_active
        if not is_active:
            revoke_all_for_user(session, teacher.id)
    teacher.updated_by = actor.user_id
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("Another teacher already uses this number.", code="PHONE_TAKEN") from exc
    after = audit.snapshot(teacher, *_TEACHER_FIELDS)
    diff = audit.changed_fields(before, after)
    if diff["after"]:
        audit.record(
            session,
            school_id=teacher.school_id,
            actor=actor,
            action="UPDATE",
            entity_type="user",
            entity_id=teacher.id,
            before=diff["before"],
            after=diff["after"],
        )
    session.commit()
    return teacher


def reset_teacher_password(
    session: Session, actor: Actor, teacher_id: uuid.UUID
) -> tuple[User, str]:
    teacher = _get_teacher(session, teacher_id)
    temporary = generate_temp_password()
    teacher.password_hash = hash_secret(temporary)
    teacher.must_change_secret = True
    teacher.failed_attempts = 0
    teacher.locked_until = None
    teacher.updated_by = actor.user_id
    revoke_all_for_user(session, teacher.id)
    audit.record(
        session,
        school_id=teacher.school_id,
        actor=actor,
        action="RESET_PASSWORD",
        entity_type="user",
        entity_id=teacher.id,
    )
    session.commit()
    return teacher, temporary


def full_names(session: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """id -> full name for display ("recorded by", "added by") in one query."""
    if not user_ids:
        return {}
    return {
        uid: name
        for uid, name in session.execute(
            select(User.id, User.full_name).where(User.id.in_(user_ids))
        )
    }

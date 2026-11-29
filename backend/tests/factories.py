"""Test data builders. All take an unscoped (system) session from the `db` fixture."""

import itertools
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_secret
from app.modules.schools.models import School
from app.modules.schools.schemas import SchoolSettingsData
from app.modules.schools.service import create_school_records
from app.modules.users.models import Role, User

DEFAULT_PASSWORD = "Passw0rd!x"
DEFAULT_PIN = "482913"

_phones = itertools.count(9000000001)


def next_phone() -> str:
    return str(next(_phones))


def make_school(db: Session, code: str = "SVS", name: str | None = None) -> School:
    settings = SchoolSettingsData(name=name or f"School {code}", receipt_prefix=code)
    school = create_school_records(db, name=settings.name, code=code, settings=settings)
    db.commit()
    return school


def make_user(
    db: Session,
    school: School,
    role: Role,
    *,
    phone: str | None = None,
    secret: str | None = None,
    full_name: str | None = None,
    must_change: bool = False,
    is_active: bool = True,
) -> User:
    if secret is None:
        secret = DEFAULT_PIN if role is Role.STUDENT else DEFAULT_PASSWORD
    hashed = hash_secret(secret)
    user = User(
        school_id=school.id,
        role=role,
        full_name=full_name or f"{role.value.title()} {phone or ''}".strip(),
        phone=phone or next_phone(),
        password_hash=None if role is Role.STUDENT else hashed,
        pin_hash=hashed if role is Role.STUDENT else None,
        must_change_secret=must_change,
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    return user


def auth_headers(user: User) -> dict[str, str]:
    token, _ = create_access_token(user_id=user.id, school_id=user.school_id, role=user.role.value)
    return {"Authorization": f"Bearer {token}"}


@dataclass
class SchoolSet:
    """One school with a user per role: the standard cast for RBAC/IDOR tests."""

    school: School
    headmaster: User
    teacher: User
    student: User

    def headers(self, role: Role) -> dict[str, str]:
        user = {
            Role.HEADMASTER: self.headmaster,
            Role.TEACHER: self.teacher,
            Role.STUDENT: self.student,
        }[role]
        return auth_headers(user)


def make_school_set(db: Session, code: str = "SVS") -> SchoolSet:
    school = make_school(db, code=code)
    return SchoolSet(
        school=school,
        headmaster=make_user(db, school, Role.HEADMASTER, full_name=f"HM {code}"),
        teacher=make_user(db, school, Role.TEACHER, full_name=f"Teacher {code}"),
        student=make_user(db, school, Role.STUDENT, full_name=f"Parent {code}"),
    )

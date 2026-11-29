"""Test data builders. All take an unscoped (system) session from the `db` fixture."""

import itertools
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.core import clock
from app.core.audit import Actor
from app.core.security import create_access_token, hash_secret
from app.core.tenancy import TENANT_KEY, set_tenant
from app.modules.academics.models import ClassSubject, SchoolClass, Subject, TeacherClassAssignment
from app.modules.fees.models import FeeItem, FeeScope
from app.modules.schools.models import School
from app.modules.schools.schemas import SchoolSettingsData
from app.modules.schools.service import create_school_records, current_session
from app.modules.students.models import StudentSource
from app.modules.students.schemas import StudentFields
from app.modules.students.service import CreatedStudent, create_student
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


# ------------------------------------------------------------------ academics / students


@contextmanager
def scoped(db: Session, school: School) -> Iterator[Session]:
    """Temporarily scope the (normally unscoped) test session to one school."""
    previous = db.info.get(TENANT_KEY)
    set_tenant(db, school.id)
    try:
        yield db
    finally:
        db.info[TENANT_KEY] = previous


def make_subject(db: Session, school: School, code: str, name: str | None = None) -> Subject:
    subject = Subject(school_id=school.id, code=code, name=name or code.title())
    db.add(subject)
    db.commit()
    return subject


def make_class(
    db: Session,
    school: School,
    name: str = "6",
    section: str | None = "A",
    subjects: list[Subject] | None = None,
) -> SchoolClass:
    with scoped(db, school):
        session_id = current_session(db).id
    cls = SchoolClass(school_id=school.id, session_id=session_id, name=name, section=section)
    db.add(cls)
    db.flush()
    for subject in subjects or []:
        db.add(ClassSubject(school_id=school.id, class_id=cls.id, subject_id=subject.id))
    db.commit()
    return cls


def assign_teacher(
    db: Session, teacher: User, cls: SchoolClass, *, class_teacher: bool = False
) -> TeacherClassAssignment:
    row = TeacherClassAssignment(
        school_id=cls.school_id,
        teacher_user_id=teacher.id,
        class_id=cls.id,
        is_class_teacher=class_teacher,
    )
    db.add(row)
    db.commit()
    return row


def make_student(
    db: Session,
    school: School,
    cls: SchoolClass,
    *,
    full_name: str = "Aarav Sharma",
    father_name: str = "Rakesh Sharma",
    father_phone: str | None = None,
    subjects: list[Subject] | None = None,
    join_date: date | None = None,
    actor: User | None = None,
) -> CreatedStudent:
    """Create an ACTIVE student through the real service (login + PIN + subjects)."""
    data = StudentFields(
        full_name=full_name,
        father_name=father_name,
        father_phone=father_phone or next_phone(),
        class_id=cls.id,
        subject_ids=[s.id for s in subjects or []],
        join_date=join_date or clock.today_ist().replace(day=1),
    )
    with scoped(db, school):
        created = create_student(
            db,
            Actor(actor.id if actor else None, actor.role.value if actor else "SYSTEM"),
            data,
            source=StudentSource.APP,
            consent_at=clock.utcnow(),
        )
        db.commit()
    return created


def make_fee_item(
    db: Session,
    cls: SchoolClass,
    amount_rupees: int,
    *,
    subject: Subject | None = None,
    name: str | None = None,
    from_month: date | None = None,
) -> FeeItem:
    item = FeeItem(
        school_id=cls.school_id,
        session_id=cls.session_id,
        class_id=cls.id,
        scope=FeeScope.SUBJECT if subject else FeeScope.CLASS,
        subject_id=subject.id if subject else None,
        name=name or (subject.name if subject else "Tuition fee"),
        monthly_amount_paise=amount_rupees * 100,
        effective_from_month=from_month or date(2026, 4, 1),
    )
    db.add(item)
    db.commit()
    return item


def parent_headers(db: Session, created: CreatedStudent) -> dict[str, str]:
    """Headers for the family login of `created`, with the first-login change done."""
    from sqlalchemy import select

    login = db.scalar(
        select(User).where(User.phone == created.login_phone, User.role == Role.STUDENT)
    )
    assert login is not None
    login.must_change_secret = False
    db.commit()
    return auth_headers(login)

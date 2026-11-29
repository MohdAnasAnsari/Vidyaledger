"""Idempotent fixture data for Playwright E2E runs (never for production).

    docker compose exec -T api python scripts/seed_e2e.py

Creates (or resets) school E2E with known accounts:
    Headmaster  9000000001 / E2e-Head-pass1
    Teacher     9000000002 / E2e-Teach-pass1
    Student     9000000003 / PIN 246810  (parent of two children: siblings)
plus class 6-A (Mathematics, English, Science) taught by the teacher, and intake secret
E2E_INTAKE_SECRET for signing Google Form webhook calls in tests.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

import app.models_registry  # noqa: F401
from app.core import clock
from app.core.audit import Actor
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import hash_secret
from app.core.tenancy import set_tenant, system_scope
from app.modules.academics.models import (
    ClassSubject,
    SchoolClass,
    Subject,
    TeacherClassAssignment,
)
from app.modules.fees.models import FeeItem, FeeScope
from app.modules.schools.models import FeatureFlag, School, SchoolSettingsRow
from app.modules.schools.schemas import SchoolSettingsData
from app.modules.schools.service import create_school_records, current_session
from app.modules.students.models import Student, StudentSource
from app.modules.students.schemas import StudentFields
from app.modules.students.service import create_student
from app.modules.users.models import Role, User

E2E_CODE = "E2E"
E2E_INTAKE_SECRET = "e2e-intake-secret-0123456789"  # noqa: S105 (test fixture)
SUBJECTS = [("MATH", "Mathematics"), ("ENG", "English"), ("SCI", "Science")]
FEES_RUPEES = {"MATH": 300, "ENG": 200, "SCI": 400}
CHILDREN = ["E2E Child", "E2E Sibling"]
ACCOUNTS = [
    (Role.HEADMASTER, "9000000001", "E2E Headmaster", "E2e-Head-pass1"),
    (Role.TEACHER, "9000000002", "E2E Teacher", "E2e-Teach-pass1"),
    (Role.STUDENT, "9000000003", "E2E Parent", "246810"),
]


def main() -> int:
    if get_settings().is_production:
        print("Refusing to seed E2E data in production.", file=sys.stderr)
        return 1
    session = get_sessionmaker()()
    try:
        with system_scope(session):
            school = session.scalar(select(School).where(School.code == E2E_CODE))
            if school is None:
                settings = SchoolSettingsData(
                    name="E2E Public School",
                    receipt_prefix=E2E_CODE,
                    upi_vpa="e2e@upi",
                    weekly_off_days=[],
                )
                school = create_school_records(
                    session, name=settings.name, code=E2E_CODE, settings=settings
                )
            for role, phone, name, secret in ACCOUNTS:
                user = session.scalar(
                    select(User).where(
                        User.school_id == school.id, User.phone == phone, User.role == role
                    )
                )
                if user is None:
                    user = User(school_id=school.id, role=role, phone=phone, full_name=name)
                    session.add(user)
                hashed = hash_secret(secret)
                if role is Role.STUDENT:
                    user.pin_hash = hashed
                else:
                    user.password_hash = hashed
                user.full_name = name
                user.must_change_secret = False
                user.is_active = True
                user.failed_attempts = 0
                user.locked_until = None
                user.deleted_at = None
            school.intake_secret = E2E_INTAKE_SECRET
            # No weekly off: attendance specs must pass on any day of the week.
            row = session.scalar(
                select(SchoolSettingsRow).where(SchoolSettingsRow.school_id == school.id)
            )
            if row is not None and row.settings.get("weekly_off_days"):
                row.settings = {**row.settings, "weekly_off_days": []}
            # Off by default for real schools; the E2E school tests the UPI claim flow.
            upi = session.scalar(
                select(FeatureFlag).where(
                    FeatureFlag.school_id == school.id, FeatureFlag.key == "upi_pay_link"
                )
            )
            if upi is None:
                session.add(FeatureFlag(school_id=school.id, key="upi_pay_link", enabled=True))
            else:
                upi.enabled = True
            session.commit()
        _seed_academics(session, school)
    finally:
        session.close()
    print("E2E fixtures ready (school E2E).")
    return 0


def _seed_academics(session, school: School) -> None:  # type: ignore[no-untyped-def]
    set_tenant(session, school.id)
    subjects = []
    for code, name in SUBJECTS:
        subject = session.scalar(select(Subject).where(Subject.code == code))
        if subject is None:
            subject = Subject(school_id=school.id, code=code, name=name)
            session.add(subject)
            session.flush()
        subjects.append(subject)
    session_id = current_session(session).id
    cls = session.scalar(
        select(SchoolClass).where(
            SchoolClass.session_id == session_id,
            SchoolClass.name == "6",
            SchoolClass.section == "A",
        )
    )
    if cls is None:
        cls = SchoolClass(school_id=school.id, session_id=session_id, name="6", section="A")
        session.add(cls)
        session.flush()
    offered = set(
        session.scalars(select(ClassSubject.subject_id).where(ClassSubject.class_id == cls.id))
    )
    for subject in subjects:
        if subject.id not in offered:
            session.add(ClassSubject(school_id=school.id, class_id=cls.id, subject_id=subject.id))
    teacher = session.scalar(
        select(User).where(User.phone == ACCOUNTS[1][1], User.role == Role.TEACHER)
    )
    if teacher and not session.scalar(
        select(TeacherClassAssignment).where(
            TeacherClassAssignment.teacher_user_id == teacher.id,
            TeacherClassAssignment.class_id == cls.id,
        )
    ):
        session.add(
            TeacherClassAssignment(
                school_id=school.id,
                teacher_user_id=teacher.id,
                class_id=cls.id,
                is_class_teacher=True,
            )
        )
    session.flush()
    session_row = current_session(session)
    for subject in subjects:
        exists_fee = session.scalar(
            select(FeeItem).where(FeeItem.class_id == cls.id, FeeItem.subject_id == subject.id)
        )
        if exists_fee is None:
            session.add(
                FeeItem(
                    school_id=school.id,
                    session_id=session_row.id,
                    class_id=cls.id,
                    scope=FeeScope.SUBJECT,
                    subject_id=subject.id,
                    name=subject.name,
                    monthly_amount_paise=FEES_RUPEES[subject.code] * 100,
                    effective_from_month=session_row.start_date,
                )
            )
    session.flush()
    for name in CHILDREN:
        exists = session.scalar(
            select(Student).where(Student.full_name == name, Student.class_id == cls.id)
        )
        if exists is None:
            create_student(
                session,
                Actor(None, "SYSTEM"),
                StudentFields(
                    full_name=name,
                    father_name="E2E Parent",
                    father_phone=ACCOUNTS[2][1],
                    class_id=cls.id,
                    subject_ids=[s.id for s in subjects[:2]],
                    join_date=clock.month_start(clock.today_ist()),
                ),
                source=StudentSource.APP,
                consent_at=clock.utcnow(),
            )
    session.commit()


if __name__ == "__main__":
    raise SystemExit(main())

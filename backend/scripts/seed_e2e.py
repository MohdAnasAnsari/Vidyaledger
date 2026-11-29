"""Idempotent fixture data for Playwright E2E runs (never for production).

    docker compose exec -T api python scripts/seed_e2e.py

Creates (or resets) school E2E with known accounts:
    Headmaster  9000000001 / E2e-Head-pass1
    Teacher     9000000002 / E2e-Teach-pass1
    Student     9000000003 / PIN 246810
Later milestones extend this with classes, students and fee items.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

import app.models_registry  # noqa: F401
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import hash_secret
from app.core.tenancy import system_scope
from app.modules.schools.models import School
from app.modules.schools.schemas import SchoolSettingsData
from app.modules.schools.service import create_school_records
from app.modules.users.models import Role, User

E2E_CODE = "E2E"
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
                    name="E2E Public School", receipt_prefix=E2E_CODE, upi_vpa="e2e@upi"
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
            session.commit()
    finally:
        session.close()
    print("E2E fixtures ready (school E2E).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""PLATFORM_ADMIN CLI: onboard a school (brief §4, docs/ONBOARD_NEW_SCHOOL.md).

    docker compose run --rm api python scripts/create_school.py \
        --name "Demo Public School" --code DPS --prefix DPS \
        --hm-name "Asha Verma" --hm-phone 9876543210

Creates the school, default settings and feature flags, the current academic session and
the first Headmaster, then prints the Headmaster's one-time password (shown once).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError
from sqlalchemy import select

import app.models_registry  # noqa: F401
from app.core import audit
from app.core.audit import Actor
from app.core.db import get_sessionmaker
from app.core.tenancy import set_tenant, system_scope
from app.core.validators import normalize_indian_mobile
from app.modules.schools.models import School
from app.modules.schools.schemas import SchoolSettingsData
from app.modules.schools.service import create_school_records
from app.modules.users.models import Role
from app.modules.users.service import create_user

PLATFORM = Actor(user_id=None, role="PLATFORM_ADMIN")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--name", required=True, help="School name as printed on invoices")
    parser.add_argument("--code", required=True, help="Short unique code, e.g. DPS (used in URLs)")
    parser.add_argument("--prefix", help="Invoice prefix (2-10 A-Z/0-9). Default: the code")
    parser.add_argument("--address", default="")
    parser.add_argument("--phone", default="", help="School phone shown on invoices")
    parser.add_argument("--upi-vpa", default=None, help="UPI VPA for 'Pay via UPI' (optional)")
    parser.add_argument("--session-start-month", type=int, default=4)
    parser.add_argument("--hm-name", required=True, help="First Headmaster's full name")
    parser.add_argument("--hm-phone", required=True, help="First Headmaster's mobile")
    parser.add_argument("--hm-password", default=None, help="Optional; generated if omitted")
    args = parser.parse_args(argv)

    code = args.code.strip().upper()
    try:
        settings = SchoolSettingsData(
            name=args.name.strip(),
            address=args.address,
            phone=args.phone,
            upi_vpa=args.upi_vpa,
            receipt_prefix=(args.prefix or code).upper(),
            session_start_month=args.session_start_month,
        )
    except ValidationError as exc:
        print(f"Invalid settings:\n{exc}", file=sys.stderr)
        return 2

    session = get_sessionmaker()()
    try:
        with system_scope(session):
            if session.scalar(select(School).where(School.code == code)):
                print(f"A school with code {code} already exists.", file=sys.stderr)
                return 1
            school = create_school_records(
                session, name=settings.name, code=code, settings=settings
            )
            audit.record(
                session,
                school_id=school.id,
                actor=PLATFORM,
                action="CREATE",
                entity_type="school",
                entity_id=school.id,
                after={"name": school.name, "code": school.code},
            )
        set_tenant(session, school.id)
        hm, password = create_user(
            session,
            PLATFORM,
            role=Role.HEADMASTER,
            full_name=" ".join(args.hm_name.split()),
            phone=str(normalize_indian_mobile(args.hm_phone)),
            password=args.hm_password,
        )
        session.commit()
    finally:
        session.close()

    print(f"School created: {school.name} ({school.code})")
    print(f"Headmaster:     {hm.full_name}, mobile {hm.phone}")
    print(f"One-time password (shown once; must be changed at first login): {password}")
    print(f"Google Form intake secret: {school.intake_secret}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

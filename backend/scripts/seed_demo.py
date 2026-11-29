"""Realistic demo school (brief §12): 10 classes, 6 teachers, 500 students (Hindi and English
names, siblings sharing a phone, a few mid-year joiners and leavers) and 12 months of dues,
payments, invoices, student + teacher attendance, holidays and teacher payments.

Run inside the API container on an empty or dev database:
    make seed                 (= docker compose run --rm api python -m scripts.seed_demo)
    python -m scripts.seed_demo --code DEMO2 --students 200

Refuses to run in production. Deterministic (fixed random seed). Every login gets the same demo
PIN/password (printed at the end) so testers can sign in without the one-time secrets.
"""

import argparse
import random
import sys
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import insert, select, update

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
from app.modules.attendance.models import (
    AttendanceStatus,
    Holiday,
    StudentAttendance,
    TeacherAttendance,
    TeacherSource,
)
from app.modules.fees import service as fees_service
from app.modules.fees.models import FeeItem, FeeScope
from app.modules.payments import service as payments_service
from app.modules.payments.models import PaymentMode, PaymentStatus
from app.modules.payments.schemas import PaymentIn
from app.modules.payroll.models import TeacherPayment
from app.modules.schools.models import School
from app.modules.schools.schemas import SchoolSettingsData
from app.modules.schools.service import create_school_records, current_session
from app.modules.students import service as students_service
from app.modules.students.models import Student, StudentSource
from app.modules.students.schemas import StudentFields
from app.modules.users.deps import CurrentUser
from app.modules.users.models import Role, User

IST = ZoneInfo("Asia/Kolkata")
DEMO_PIN = "135790"
DEMO_PASSWORD = "Demo-School-2026"  # noqa: S105 (published demo login)
HM_PHONE = "9100000001"

FIRST_EN = [
    "Aarav",
    "Vivaan",
    "Aditya",
    "Vihaan",
    "Arjun",
    "Sai",
    "Reyansh",
    "Ayaan",
    "Krishna",
    "Ishaan",
    "Ananya",
    "Diya",
    "Saanvi",
    "Aadhya",
    "Pari",
    "Anika",
    "Navya",
    "Myra",
    "Riya",
    "Sara",
    "Kabir",
    "Rohan",
    "Kavya",
    "Meera",
    "Nikhil",
    "Pooja",
    "Rahul",
    "Sneha",
    "Tanvi",
    "Yash",
    "Zoya",
    "Imran",
    "Farhan",
    "Ayesha",
    "Harpreet",
    "Gurleen",
]
LAST_EN = [
    "Sharma",
    "Verma",
    "Gupta",
    "Singh",
    "Yadav",
    "Khan",
    "Patel",
    "Kumar",
    "Mishra",
    "Tiwari",
    "Chauhan",
    "Ansari",
    "Joshi",
    "Pandey",
    "Saxena",
    "Rawat",
    "Kaur",
    "Ali",
]
FIRST_HI = [
    "आरव",
    "विहान",
    "अर्जुन",
    "कृष्णा",
    "अनन्या",
    "दिया",
    "सान्वी",
    "कविता",
    "राहुल",
    "पूजा",
    "सुमित",
    "नेहा",
    "रोहित",
    "प्रिया",
    "अंकित",
    "स्नेहा",
]
LAST_HI = ["शर्मा", "वर्मा", "गुप्ता", "सिंह", "यादव", "मिश्रा", "तिवारी", "पांडेय", "जोशी"]
FATHER_EN = [
    "Rakesh",
    "Suresh",
    "Mahesh",
    "Ramesh",
    "Dinesh",
    "Anil",
    "Sunil",
    "Manoj",
    "Sanjay",
    "Vijay",
    "Ajay",
    "Pankaj",
    "Salim",
    "Javed",
    "Gurpreet",
    "Mohan",
]
FATHER_HI = ["राकेश", "सुरेश", "महेश", "रमेश", "दिनेश", "अनिल", "सुनील", "मनोज"]
TEACHERS = [
    "Sunita Sharma",
    "Rajesh Kumar",
    "Farah Khan",
    "Amit Verma",
    "Neha Joshi",
    "Harish Rawat",
]
SUBJECTS = [
    ("HIN", "Hindi"),
    ("ENG", "English"),
    ("MATH", "Mathematics"),
    ("EVS", "EVS"),
    ("SCI", "Science"),
    ("SST", "Social Science"),
    ("COMP", "Computer"),
]
HOLIDAYS = [
    (date(2026, 1, 26), "Republic Day"),
    (date(2026, 3, 4), "Holi"),
    (date(2026, 4, 3), "Good Friday"),
    (date(2026, 8, 15), "Independence Day"),
    (date(2026, 8, 28), "Raksha Bandhan"),
    (date(2026, 10, 2), "Gandhi Jayanti"),
    (date(2026, 10, 20), "Dussehra"),
    (date(2026, 11, 9), "Diwali"),
    (date(2025, 12, 25), "Christmas"),
]


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def phone(n: int) -> str:
    return f"9{n:09d}"


def ist(day: date, hour: int, minute: int) -> datetime:
    return datetime.combine(day, dtime(hour, minute), IST).astimezone(UTC)


def months_back(count: int) -> list[date]:
    current = clock.month_start(clock.today_ist())
    return [clock.add_months(current, -i) for i in range(count - 1, -1, -1)]


def build(code: str, total_students: int, month_count: int) -> None:
    rng = random.Random(2026)  # noqa: S311 (reproducible demo data, not security)
    session = get_sessionmaker()()
    months = months_back(month_count)
    start = months[0]
    today = clock.today_ist()
    try:
        with system_scope(session):
            if session.scalar(select(School.id).where(School.code == code)):
                sys.exit(
                    f"School {code} already exists. Use --code NEW or reset the DB (make clean)."
                )
            settings = SchoolSettingsData(
                name="Saraswati Vidya Mandir (Demo)",
                address="Station Road, Barabanki, Uttar Pradesh 225001",
                phone=HM_PHONE,
                receipt_prefix=code,
                upi_vpa="demo.school@upi",
            )
            school = create_school_records(
                session, name=settings.name, code=code, settings=settings
            )
            session.commit()
        set_tenant(session, school.id)
        password_hash = hash_secret(DEMO_PASSWORD)
        hm = User(
            school_id=school.id,
            role=Role.HEADMASTER,
            phone=HM_PHONE,
            full_name="Ramesh Chandra Tripathi",
            password_hash=password_hash,
            must_change_secret=False,
        )
        teachers = [
            User(
                school_id=school.id,
                role=Role.TEACHER,
                phone=phone(100000011 + i),
                full_name=name,
                password_hash=password_hash,
                must_change_secret=False,
            )
            for i, name in enumerate(TEACHERS)
        ]
        session.add_all([hm, *teachers])
        session.flush()
        hm_actor = Actor(hm.id, Role.HEADMASTER.value)
        hm_user = CurrentUser(
            id=hm.id,
            school_id=school.id,
            role=Role.HEADMASTER,
            full_name=hm.full_name,
            phone=hm.phone,
            must_change_secret=False,
        )

        # ---- academics + fee structure
        log("classes, subjects, fees")
        session_id = current_session(session).id
        subjects = {c: Subject(school_id=school.id, code=c, name=n) for c, n in SUBJECTS}
        session.add_all(subjects.values())
        session.flush()
        classes: list[SchoolClass] = []
        class_subjects: dict[uuid.UUID, list[Subject]] = {}
        for grade in range(1, 11):
            cls = SchoolClass(
                school_id=school.id,
                session_id=session_id,
                name=str(grade),
                section="A",
                display_order=grade,
            )
            session.add(cls)
            session.flush()
            codes = ["HIN", "ENG", "MATH"] + (["EVS"] if grade <= 5 else ["SCI", "SST"])
            if grade >= 6:
                codes.append("COMP")
            offered = [subjects[c] for c in codes]
            session.add_all(
                ClassSubject(school_id=school.id, class_id=cls.id, subject_id=s.id) for s in offered
            )
            # Class tuition + optional Computer; tuition rose in April (mid-history fee change).
            tuition = 300 + 40 * grade
            session.add(
                FeeItem(
                    school_id=school.id,
                    session_id=session_id,
                    class_id=cls.id,
                    scope=FeeScope.CLASS,
                    name="Tuition fee",
                    monthly_amount_paise=(tuition - 30) * 100,
                    effective_from_month=start,
                    effective_to_month=date(2026, 3, 1),
                )
            )
            session.add(
                FeeItem(
                    school_id=school.id,
                    session_id=session_id,
                    class_id=cls.id,
                    scope=FeeScope.CLASS,
                    name="Tuition fee",
                    monthly_amount_paise=tuition * 100,
                    effective_from_month=date(2026, 4, 1),
                )
            )
            if grade >= 6:
                session.add(
                    FeeItem(
                        school_id=school.id,
                        session_id=session_id,
                        class_id=cls.id,
                        scope=FeeScope.SUBJECT,
                        subject_id=subjects["COMP"].id,
                        name="Computer lab",
                        monthly_amount_paise=150 * 100,
                        effective_from_month=start,
                    )
                )
            classes.append(cls)
            class_subjects[cls.id] = offered
        for i, cls in enumerate(classes):
            teacher = teachers[i % len(teachers)]
            session.add(
                TeacherClassAssignment(
                    school_id=school.id,
                    teacher_user_id=teacher.id,
                    class_id=cls.id,
                    is_class_teacher=True,
                )
            )
        session.add_all(
            Holiday(school_id=school.id, date=d, name=n) for d, n in HOLIDAYS if start <= d <= today
        )
        session.commit()

        # ---- students (siblings share the father's phone and one login)
        log(f"{total_students} students")
        families: list[tuple[str, str]] = []
        students: list[Student] = []
        per_class = total_students // len(classes)
        for index in range(total_students):
            cls = classes[min(index // per_class, len(classes) - 1)]
            hindi = rng.random() < 0.15
            if families and rng.random() < 0.08:  # a younger/older sibling
                father_phone, father_name = rng.choice(families)
            else:
                father_phone = phone(200000000 + index)
                father_name = (
                    f"{rng.choice(FATHER_HI)} {rng.choice(LAST_HI)}"
                    if hindi
                    else f"{rng.choice(FATHER_EN)} {rng.choice(LAST_EN)}"
                )
                families.append((father_phone, father_name))
            surname = father_name.split()[-1]
            first = rng.choice(FIRST_HI if hindi else FIRST_EN)
            join = (
                start
                if rng.random() > 0.06
                else rng.choice(months[2:]) + timedelta(days=rng.randint(0, 20))
            )
            offered = class_subjects[cls.id]
            chosen = [s for s in offered if s.code != "COMP" or rng.random() < 0.6]
            created = students_service.create_student(
                session,
                hm_actor,
                StudentFields(
                    full_name=f"{first} {surname}",
                    father_name=father_name,
                    father_phone=father_phone,
                    class_id=cls.id,
                    subject_ids=[s.id for s in chosen],
                    join_date=min(join, today),
                    address="Barabanki",
                ),
                source=StudentSource.APP if rng.random() < 0.7 else StudentSource.GOOGLE_FORM,
                consent_at=clock.utcnow(),
            )
            students.append(created.student)
            if index % 100 == 99:
                session.commit()
                log(f"  {index + 1} students")
        session.commit()
        leavers = rng.sample(students, k=max(1, total_students // 40))
        for student in leavers:
            leave = rng.choice(months[3:-1]) + timedelta(days=rng.randint(5, 25))
            if leave > student.join_date:
                students_service.mark_left(session, hm_actor, student.id, leave)
        # Same demo PIN for every family login, no forced change (testers sign straight in).
        session.execute(
            update(User)
            .where(User.school_id == school.id, User.role == Role.STUDENT)
            .values(pin_hash=hash_secret(DEMO_PIN), must_change_secret=False)
        )
        session.commit()

        # ---- dues month by month, then payments (FIFO, invoices, credit)
        log("dues and payments")
        habits = {
            s.id: rng.choices(["prompt", "late", "partial", "defaulter"], weights=[60, 20, 12, 8])[
                0
            ]
            for s in students
        }
        payments = 0
        for month in months:
            fees_service.generate_month(session, month, hm_actor)
            session.commit()
            for student in students:
                habit = habits[student.id]
                if habit == "defaulter" and month >= months[-4]:
                    continue  # stopped paying a few months ago
                if habit == "late" and rng.random() < 0.5:
                    continue  # pays two months together next time
                # Only months up to this one: record_payment creates the real current month's
                # due early, and families don't prepay the future.
                pending = sum(
                    d.outstanding_paise
                    for d in fees_service.outstanding_dues(session, student.id)
                    if d.month <= month
                )
                if pending <= 0:
                    continue
                amount = pending if habit != "partial" else max(100_00, pending // 2 // 100 * 100)
                paid_on = min(month + timedelta(days=rng.randint(3, 20)), today)
                payments_service.record_payment(
                    session,
                    hm_user,
                    student.id,
                    PaymentIn(
                        amount_paise=amount,
                        paid_on=paid_on,
                        mode=PaymentMode.UPI if rng.random() < 0.35 else PaymentMode.CASH,
                        reference=f"{rng.randint(10**11, 10**12 - 1)}"
                        if rng.random() < 0.35
                        else None,
                    ),
                    idempotency_key=uuid.uuid4().hex,
                )
                payments += 1
            log(f"  {month:%b %Y}: {payments} payments so far")

        # ---- attendance (bulk insert: ~125k rows)
        log("attendance")
        class_teacher = {cls.id: teachers[i % len(teachers)].id for i, cls in enumerate(classes)}
        holidays = {d for d, _ in HOLIDAYS}
        day = start
        student_rows: list[dict[str, object]] = []
        teacher_rows: list[dict[str, object]] = []
        while day <= today:
            if day.weekday() != 6 and day not in holidays:
                for student in students:
                    if student.join_date > day or (student.leave_date and day > student.leave_date):
                        continue
                    if day == today and rng.random() < 0.4:
                        continue  # today's register is still being filled
                    status = rng.choices(
                        [
                            AttendanceStatus.PRESENT,
                            AttendanceStatus.ABSENT,
                            AttendanceStatus.LEAVE,
                            AttendanceStatus.HALF_DAY,
                        ],
                        weights=[88, 7, 3, 2],
                    )[0]
                    student_rows.append(
                        {
                            "id": uuid.uuid4(),
                            "school_id": school.id,
                            "student_id": student.id,
                            "class_id": student.class_id,
                            "date": day,
                            "status": status,
                            "marked_by": class_teacher[student.class_id],
                            "marked_at": ist(day, 9, 30),
                        }
                    )
                for teacher in teachers:
                    if rng.random() < 0.05:
                        continue  # forgot to tap: shows as "Not marked"
                    teacher_rows.append(
                        {
                            "id": uuid.uuid4(),
                            "school_id": school.id,
                            "teacher_user_id": teacher.id,
                            "date": day,
                            "status": AttendanceStatus.PRESENT,
                            "check_in_at": ist(day, 7, rng.randint(20, 59)),
                            "source": TeacherSource.SELF,
                            "marked_by": teacher.id,
                        }
                    )
            day += timedelta(days=1)
        for chunk in range(0, len(student_rows), 5000):
            session.execute(insert(StudentAttendance), student_rows[chunk : chunk + 5000])
        session.execute(insert(TeacherAttendance), teacher_rows)
        session.commit()

        # ---- teacher payments: salary for each finished month, sometimes advance + balance
        log("teacher payments")
        for teacher in teachers:
            salary = rng.choice([12000, 14000, 15000, 16500, 18000]) * 100
            for month in months[:-1]:
                paid_on = clock.add_months(month, 1) + timedelta(days=rng.randint(0, 4))
                parts = [salary] if rng.random() < 0.8 else [salary // 3, salary - salary // 3]
                for part in parts:
                    session.add(
                        TeacherPayment(
                            school_id=school.id,
                            teacher_user_id=teacher.id,
                            for_month=month,
                            amount_paise=part,
                            paid_on=min(paid_on, today),
                            mode=PaymentMode.UPI if rng.random() < 0.5 else PaymentMode.CASH,
                            recorded_by=hm.id,
                            status=PaymentStatus.ACTIVE,
                            created_by=hm.id,
                        )
                    )
        session.commit()

        log("done")
        print(
            f"""
Demo school {code} ready: {len(classes)} classes, {len(teachers)} teachers,
{total_students} students ({len(families)} families), {len(leavers)} left, {payments} payments,
{len(student_rows)} student + {len(teacher_rows)} teacher attendance rows.

  Headmaster : {HM_PHONE} / {DEMO_PASSWORD}
  Teachers   : {teachers[0].phone} ... {teachers[-1].phone} / {DEMO_PASSWORD}
  Families   : any student's father phone (e.g. {students[0].father_phone}) / PIN {DEMO_PIN}
"""
        )
    finally:
        session.close()


def main() -> int:
    if get_settings().is_production:
        print("Refusing to seed demo data in production.", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--code", default="DEMO", help="school code (default DEMO)")
    parser.add_argument("--students", type=int, default=500)
    parser.add_argument("--months", type=int, default=12)
    args = parser.parse_args()
    started = time.monotonic()
    build(args.code.upper(), args.students, args.months)
    print(f"Took {time.monotonic() - started:.0f} s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

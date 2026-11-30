"""School configuration rules: settings, feature flags, academic sessions."""

import secrets
import uuid
from datetime import date, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit, clock
from app.core.audit import Actor
from app.core.errors import Conflict, FeatureDisabled, NotFound
from app.core.tenancy import current_tenant
from app.modules.schools.models import (
    AcademicSession,
    FeatureFlag,
    School,
    SchoolSettingsRow,
    SchoolStatus,
)
from app.modules.schools.schemas import (
    FEATURE_FLAG_DEFAULTS,
    AcademicSessionIn,
    SchoolSettingsData,
    SchoolSettingsPatch,
)


def session_bounds_for(today: date, start_month: int) -> tuple[str, date, date]:
    """The academic session containing `today`, e.g. ('2026-27', 2026-04-01, 2027-03-31)."""
    start_year = today.year if today.month >= start_month else today.year - 1
    start = date(start_year, start_month, 1)
    end = clock.add_months(start, 12) - timedelta(days=1)
    name = f"{start_year}-{(start_year + 1) % 100:02d}"
    return name, start, end


def new_intake_secret() -> str:
    return secrets.token_urlsafe(32)


def create_school_records(
    session: Session, *, name: str, code: str, settings: SchoolSettingsData
) -> School:
    """Create a school with default settings, flags and current session. Caller holds a
    system scope and commits. Used by scripts/create_school.py and tests."""
    school = School(
        name=name, code=code, status=SchoolStatus.ACTIVE, intake_secret=new_intake_secret()
    )
    session.add(school)
    session.flush()
    session.add(SchoolSettingsRow(school_id=school.id, settings=settings.model_dump()))
    for key, enabled in FEATURE_FLAG_DEFAULTS.items():
        session.add(FeatureFlag(school_id=school.id, key=key, enabled=enabled))
    session_name, start, end = session_bounds_for(clock.today_ist(), settings.session_start_month)
    session.add(
        AcademicSession(
            school_id=school.id,
            name=session_name,
            start_date=start,
            end_date=end,
            is_current=True,
        )
    )
    session.flush()
    return school


def get_school(session: Session, school_id: uuid.UUID) -> School:
    school = session.get(School, school_id)
    if school is None:
        raise NotFound()
    return school


def rotate_intake_secret(session: Session, actor: Actor, school_id: uuid.UUID) -> School:
    school = get_school(session, school_id)
    school.intake_secret = new_intake_secret()
    audit.record(
        session,
        school_id=school.id,
        actor=actor,
        action="ROTATE_SECRET",
        entity_type="school",
        entity_id=school.id,
    )
    session.commit()
    return school


# ------------------------------------------------------------------ settings


def _settings_row(session: Session) -> SchoolSettingsRow:
    row = session.scalar(select(SchoolSettingsRow))
    if row is None:
        raise NotFound("School settings missing.")
    return row


def get_settings(session: Session) -> SchoolSettingsData:
    return SchoolSettingsData.model_validate(_settings_row(session).settings)


def update_settings(
    session: Session, actor: Actor, patch: SchoolSettingsPatch
) -> SchoolSettingsData:
    row = _settings_row(session)
    before = SchoolSettingsData.model_validate(row.settings)
    changes = patch.model_dump(exclude_unset=True)
    after = before.model_copy(update=changes)
    after = SchoolSettingsData.model_validate(after.model_dump())  # re-validate merged result
    row.settings = after.model_dump()
    row.updated_by = actor.user_id
    if "name" in changes:
        get_school(session, row.school_id).name = after.name
    diff = audit.changed_fields(before.model_dump(), after.model_dump())
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="UPDATE",
        entity_type="school_settings",
        entity_id=row.school_id,
        before=diff["before"],
        after=diff["after"],
    )
    session.commit()
    return after


def logo_version(logo_path: str | None) -> str | None:
    """Short token that changes with every upload (the key's file name)."""
    return logo_path.rsplit("/", 1)[-1] if logo_path else None


def set_logo_path(session: Session, actor: Actor, logo_path: str | None) -> None:
    row = _settings_row(session)
    data = SchoolSettingsData.model_validate(row.settings)
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="UPDATE",
        entity_type="school_settings",
        entity_id=row.school_id,
        before={"logo_path": data.logo_path},
        after={"logo_path": logo_path},
    )
    row.settings = data.model_copy(update={"logo_path": logo_path}).model_dump()
    session.commit()


# ------------------------------------------------------------------ feature flags


def get_flags(session: Session) -> dict[str, bool]:
    flags = dict(FEATURE_FLAG_DEFAULTS)
    for flag in session.scalars(select(FeatureFlag)):
        if flag.key in flags:
            flags[flag.key] = flag.enabled
    return flags


def is_enabled(session: Session, key: str) -> bool:
    return get_flags(session).get(key, False)


def ensure_enabled(session: Session, key: str) -> None:
    if not is_enabled(session, key):
        raise FeatureDisabled(details={"feature": key})


def update_flags(session: Session, actor: Actor, changes: dict[str, bool]) -> dict[str, bool]:
    school_id = current_tenant(session)
    existing = {f.key: f for f in session.scalars(select(FeatureFlag))}
    before = get_flags(session)
    for key, enabled in changes.items():
        flag = existing.get(key)
        if flag is None:
            session.add(
                FeatureFlag(school_id=school_id, key=key, enabled=enabled, created_by=actor.user_id)
            )
        else:
            flag.enabled = enabled
            flag.updated_by = actor.user_id
    after = {**before, **changes}
    diff = audit.changed_fields(before, after)
    if diff["after"]:
        audit.record(
            session,
            school_id=school_id,
            actor=actor,
            action="UPDATE",
            entity_type="feature_flags",
            entity_id=school_id,
            before=diff["before"],
            after=diff["after"],
        )
    session.commit()
    return after


# ------------------------------------------------------------------ academic sessions


def list_sessions(session: Session) -> list[AcademicSession]:
    return list(
        session.scalars(select(AcademicSession).order_by(AcademicSession.start_date.desc()))
    )


def current_session(session: Session) -> AcademicSession:
    current = session.scalar(select(AcademicSession).where(AcademicSession.is_current.is_(True)))
    if current is None:
        raise NotFound("No current academic session. The headmaster must set one.")
    return current


def get_session_by_id(session: Session, session_id: uuid.UUID) -> AcademicSession:
    found = session.scalar(select(AcademicSession).where(AcademicSession.id == session_id))
    if found is None:
        raise NotFound("Academic session not found.")
    return found


_SESSION_FIELDS = ("name", "start_date", "end_date", "is_current")


def create_session(session: Session, actor: Actor, data: AcademicSessionIn) -> AcademicSession:
    school_id = current_tenant(session)
    if data.make_current:
        session.execute(update(AcademicSession).values(is_current=False))
    row = AcademicSession(
        school_id=school_id,
        name=data.name,
        start_date=data.start_date,
        end_date=data.end_date,
        is_current=data.make_current,
        created_by=actor.user_id,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("A session with this name already exists.", code="SESSION_EXISTS") from exc
    audit.record(
        session,
        school_id=school_id,
        actor=actor,
        action="CREATE",
        entity_type="academic_session",
        entity_id=row.id,
        after=audit.snapshot(row, *_SESSION_FIELDS),
    )
    session.commit()
    return row


def make_session_current(session: Session, actor: Actor, session_id: uuid.UUID) -> AcademicSession:
    row = get_session_by_id(session, session_id)
    previous = session.scalar(select(AcademicSession).where(AcademicSession.is_current.is_(True)))
    if previous is not None and previous.id == row.id:
        return row
    session.execute(update(AcademicSession).values(is_current=False))
    session.flush()
    row.is_current = True
    row.updated_by = actor.user_id
    audit.record(
        session,
        school_id=row.school_id,
        actor=actor,
        action="UPDATE",
        entity_type="academic_session",
        entity_id=row.id,
        before={"current_session": previous.name if previous else None},
        after={"current_session": row.name},
    )
    session.commit()
    return row

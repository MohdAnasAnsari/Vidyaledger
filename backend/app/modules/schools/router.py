import uuid

from fastapi import APIRouter, status
from pydantic import BaseModel

from app.core.db import DbSession
from app.modules.schools import service
from app.modules.schools.schemas import (
    AcademicSessionIn,
    AcademicSessionOut,
    FeatureFlagsPatch,
    SchoolSettingsPatch,
    SettingsOut,
)
from app.modules.users.deps import AuthUser, HeadmasterUser

router = APIRouter(tags=["school"])


class IntakeConfigOut(BaseModel):
    webhook_path: str
    secret: str


def _settings_out(session: DbSession, school_id: uuid.UUID) -> SettingsOut:
    data = service.get_settings(session)
    school = service.get_school(session, school_id)
    return SettingsOut(**data.model_dump(), school_id=school.id, code=school.code)


@router.get("/settings")
def get_settings(user: HeadmasterUser, session: DbSession) -> SettingsOut:
    return _settings_out(session, user.school_id)


@router.patch("/settings")
def update_settings(
    data: SchoolSettingsPatch, user: HeadmasterUser, session: DbSession
) -> SettingsOut:
    service.update_settings(session, user.actor, data)
    return _settings_out(session, user.school_id)


@router.get("/feature-flags")
def get_feature_flags(_: AuthUser, session: DbSession) -> dict[str, bool]:
    """Every role may read flags (the UI hides disabled features); only the HM changes them."""
    return service.get_flags(session)


@router.patch("/feature-flags")
def update_feature_flags(
    data: FeatureFlagsPatch, user: HeadmasterUser, session: DbSession
) -> dict[str, bool]:
    return service.update_flags(session, user.actor, {str(k): v for k, v in data.flags.items()})


@router.get("/sessions")
def list_sessions(_: AuthUser, session: DbSession) -> list[AcademicSessionOut]:
    return [AcademicSessionOut.model_validate(s) for s in service.list_sessions(session)]


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_session(
    data: AcademicSessionIn, user: HeadmasterUser, session: DbSession
) -> AcademicSessionOut:
    return AcademicSessionOut.model_validate(service.create_session(session, user.actor, data))


@router.post("/sessions/{session_id}/make-current")
def make_session_current(
    session_id: uuid.UUID, user: HeadmasterUser, session: DbSession
) -> AcademicSessionOut:
    return AcademicSessionOut.model_validate(
        service.make_session_current(session, user.actor, session_id)
    )


@router.get("/settings/intake")
def get_intake_config(user: HeadmasterUser, session: DbSession) -> IntakeConfigOut:
    """What the HM pastes into the Google Apps Script (docs/DEPLOYMENT.md)."""
    school = service.get_school(session, user.school_id)
    return IntakeConfigOut(
        webhook_path=f"/api/v1/intake/google-form/{school.code}", secret=school.intake_secret
    )


@router.post("/settings/intake/rotate")
def rotate_intake_secret(user: HeadmasterUser, session: DbSession) -> IntakeConfigOut:
    school = service.rotate_intake_secret(session, user.actor, user.school_id)
    return IntakeConfigOut(
        webhook_path=f"/api/v1/intake/google-form/{school.code}", secret=school.intake_secret
    )

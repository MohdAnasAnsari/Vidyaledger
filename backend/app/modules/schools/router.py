import uuid

from fastapi import APIRouter, Response, UploadFile, status
from pydantic import BaseModel

from app.core import files
from app.core.config import get_settings as get_app_settings
from app.core.db import DbSession
from app.core.errors import NotFound, ValidationFailed
from app.core.storage import StorageError, get_storage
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


MAX_LOGO_BYTES = 1024 * 1024


@router.post("/settings/logo")
def upload_logo(file: UploadFile, user: HeadmasterUser, session: DbSession) -> SettingsOut:
    """School logo for the app header and invoices: PNG or JPEG up to 1 MB (magic bytes).

    Each upload gets a fresh key, so the key doubles as a cache-busting version.
    """
    data = file.file.read(MAX_LOGO_BYTES + 1)
    if len(data) > MAX_LOGO_BYTES:
        raise ValidationFailed("The logo must be 1 MB or smaller.", code="FILE_TOO_LARGE")
    kind = files.detect(data)
    if kind not in (files.PNG, files.JPEG):
        raise ValidationFailed("Upload a PNG or JPEG image.", code="FILE_TYPE_NOT_ALLOWED")
    key = f"schools/{user.school_id}/logo-{uuid.uuid4().hex[:12]}.{kind.extension}"
    get_storage().put(get_app_settings().s3_bucket_invoices, key, data, kind.mime)
    service.set_logo_path(session, user.actor, key)
    return _settings_out(session, user.school_id)


@router.delete("/settings/logo")
def remove_logo(user: HeadmasterUser, session: DbSession) -> SettingsOut:
    """Back to the VidyaLedger logo in the app; invoices print without a logo."""
    service.set_logo_path(session, user.actor, None)
    return _settings_out(session, user.school_id)


@router.get("/school/logo")
def school_logo(_: AuthUser, session: DbSession, v: str | None = None) -> Response:
    """The school's logo for every signed-in user. `v` (from /me `school_logo`) makes the
    URL change with each upload, so a matching request may be cached for a long time."""
    logo_path = service.get_settings(session).logo_path
    if not logo_path:
        raise NotFound("This school has no logo.")
    try:
        data = get_storage().get(get_app_settings().s3_bucket_invoices, logo_path)
    except StorageError as exc:
        raise NotFound("The logo is unavailable right now.") from exc
    current = service.logo_version(logo_path)
    cache = "private, max-age=31536000, immutable" if v == current else "private, no-cache"
    mime = files.PNG.mime if logo_path.lower().endswith(".png") else files.JPEG.mime
    return Response(content=data, media_type=mime, headers={"Cache-Control": cache})

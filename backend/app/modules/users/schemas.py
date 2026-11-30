import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.validators import IndianMobile, PersonName
from app.modules.schools.schemas import SchoolBrief
from app.modules.users.models import Role

LoginKind = Literal["student", "staff"]


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: LoginKind
    phone: IndianMobile
    secret: Annotated[str, Field(min_length=1, max_length=128)]
    school_code: Annotated[str, Field(max_length=32)] | None = None


class ChangeSecretIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_secret: Annotated[str, Field(min_length=1, max_length=128)]
    new_secret: Annotated[str, Field(min_length=1, max_length=128)]


class LinkedStudent(BaseModel):
    id: uuid.UUID
    full_name: str
    class_label: str | None = None
    roll_no: int | None = None


class MeOut(BaseModel):
    id: uuid.UUID
    role: Role
    full_name: str
    phone: str
    must_change_secret: bool
    school: SchoolBrief
    # Version token for GET /school/logo?v=…; null = no logo uploaded.
    school_logo: str | None = None
    feature_flags: dict[str, bool]
    students: list[LinkedStudent] = Field(default_factory=list)


class TokenOut(BaseModel):
    status: Literal["ok"] = "ok"
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int
    user: MeOut


class ChooseSchoolOut(BaseModel):
    status: Literal["choose_school"] = "choose_school"
    schools: list[SchoolBrief]


# ------------------------------------------------------------------ teachers


class TeacherIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: PersonName
    phone: IndianMobile
    password: Annotated[str, Field(min_length=8, max_length=128)] | None = None


class TeacherPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: PersonName | None = None
    phone: IndianMobile | None = None
    is_active: bool | None = None


class TeacherOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    phone: str
    is_active: bool
    must_change_secret: bool
    last_login_at: datetime | None
    created_at: datetime


class TeacherCreatedOut(TeacherOut):
    """Returned once on create/reset: the one-time password to hand to the teacher."""

    temporary_password: str


class OneTimeSecretOut(BaseModel):
    temporary_secret: str

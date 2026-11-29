import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Weekday = Literal["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]

FEATURE_FLAG_DEFAULTS: dict[str, bool] = {
    "attendance_students": True,
    "attendance_teachers": True,
    "notices": True,
    "payroll": True,
    "upi_pay_link": False,
    "google_form_intake": True,
}
FeatureKey = Literal[
    "attendance_students",
    "attendance_teachers",
    "notices",
    "payroll",
    "upi_pay_link",
    "google_form_intake",
]


def _default_off_days() -> list[Weekday]:
    return ["SUN"]


UpiVpa = Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{2,64}@[A-Za-z0-9]{2,32}$")]
ReceiptPrefix = Annotated[str, Field(pattern=r"^[A-Z0-9]{2,10}$")]


class SchoolSettingsData(BaseModel):
    """school_settings.settings JSONB, validated (brief §4)."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=2, max_length=160)]
    address: Annotated[str, Field(max_length=400)] = ""
    phone: Annotated[str, Field(max_length=20)] = ""
    logo_path: str | None = None
    upi_vpa: UpiVpa | None = None
    receipt_prefix: ReceiptPrefix = "SCH"
    session_start_month: Annotated[int, Field(ge=1, le=12)] = 4
    weekly_off_days: list[Weekday] = Field(default_factory=_default_off_days)
    # Days back a teacher may still add/edit the note on their own attendance (0 = today).
    teacher_attendance_edit_days: Annotated[int, Field(ge=0, le=31)] = 0
    # Days back a teacher may mark/edit student attendance (0 = today only). HM: any date.
    student_attendance_edit_days: Annotated[int, Field(ge=0, le=31)] = 0
    max_upload_mb: Annotated[int, Field(ge=1, le=10)] = 10
    timezone: Literal["Asia/Kolkata"] = "Asia/Kolkata"


class SchoolSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=2, max_length=160)] | None = None
    address: Annotated[str, Field(max_length=400)] | None = None
    phone: Annotated[str, Field(max_length=20)] | None = None
    upi_vpa: UpiVpa | None = None
    receipt_prefix: ReceiptPrefix | None = None
    session_start_month: Annotated[int, Field(ge=1, le=12)] | None = None
    weekly_off_days: list[Weekday] | None = None
    teacher_attendance_edit_days: Annotated[int, Field(ge=0, le=31)] | None = None
    student_attendance_edit_days: Annotated[int, Field(ge=0, le=31)] | None = None
    max_upload_mb: Annotated[int, Field(ge=1, le=10)] | None = None


class SettingsOut(SchoolSettingsData):
    school_id: uuid.UUID
    code: str


class FeatureFlagsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flags: dict[FeatureKey, bool]


class AcademicSessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(pattern=r"^\d{4}-\d{2}$")]
    start_date: date
    end_date: date
    make_current: bool = False

    @model_validator(mode="after")
    def _ordered(self) -> "AcademicSessionIn":
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        return self


class AcademicSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    start_date: date
    end_date: date
    is_current: bool


class SchoolBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str

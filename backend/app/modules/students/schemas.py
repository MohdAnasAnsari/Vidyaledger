import uuid
from datetime import date, datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.validators import IndianMobile, PersonName
from app.modules.academics.schemas import SubjectBrief
from app.modules.students.models import IntakeStatus, StudentSource, StudentStatus

RollNo = Annotated[int, Field(ge=1, le=9999)]
Address = Annotated[str, Field(max_length=400)]


class StudentFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: PersonName
    father_name: PersonName
    student_phone: IndianMobile | None = None
    father_phone: IndianMobile
    class_id: uuid.UUID
    subject_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    join_date: date
    address: Address | None = None
    dob: date | None = None
    roll_no: RollNo | None = None

    @model_validator(mode="after")
    def _dates(self) -> "StudentFields":
        if self.dob and self.dob >= self.join_date:
            raise ValueError("Date of birth must be before the joining date")
        return self


class StudentCreate(StudentFields):
    """In-app 'Add student' (brief §8.1.7)."""

    consent_confirmed: bool = Field(
        description="The parent agreed to data use (DPDP Act 2023). Required."
    )
    activate: bool = True


class IntakeApprove(StudentFields):
    """The reviewer's corrected values for a Google Form submission."""

    consent_confirmed: bool = False


class StudentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: PersonName | None = None
    father_name: PersonName | None = None
    student_phone: IndianMobile | None = None
    father_phone: IndianMobile | None = None
    address: Address | None = None
    dob: date | None = None
    roll_no: RollNo | None = None
    class_id: uuid.UUID | None = None
    join_date: date | None = None


class SubjectsChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_ids: list[uuid.UUID] = Field(max_length=30)


class LeaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_date: date


class SelectStudentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: uuid.UUID


class StudentOut(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    class_id: uuid.UUID
    class_label: str
    roll_no: int | None
    full_name: str
    father_name: str
    student_phone: str | None
    father_phone: str
    address: str | None
    dob: date | None
    join_date: date
    leave_date: date | None
    status: StudentStatus
    source: StudentSource
    consent_given_at: datetime | None
    created_by: uuid.UUID | None
    created_by_name: str | None
    approved_at: datetime | None
    subjects: list[SubjectBrief] = Field(default_factory=list)


class StudentListItem(BaseModel):
    id: uuid.UUID
    class_id: uuid.UUID
    class_label: str
    roll_no: int | None
    full_name: str
    father_name: str
    father_phone: str
    status: StudentStatus
    source: StudentSource
    created_by_name: str | None


class StudentCreatedOut(BaseModel):
    student: StudentOut
    login_phone: str | None
    one_time_pin: str | None = Field(
        description="Shown once, only when a new login was created for this phone."
    )
    login_existing: bool


class OneTimePinOut(BaseModel):
    login_phone: str
    one_time_pin: str
    linked_students: int


# ------------------------------------------------------------------ intake


class IntakeOut(BaseModel):
    id: uuid.UUID
    external_id: str
    status: IntakeStatus
    submitted_at: datetime
    normalized: dict[str, Any]
    validation_errors: list[dict[str, str]]
    duplicate_student_ids: list[str]
    consent_given_at: datetime | None
    reviewed_at: datetime | None
    reviewed_by_name: str | None
    reject_reason: str | None
    student_id: uuid.UUID | None
    suggested_class_id: uuid.UUID | None
    suggested_subject_ids: list[uuid.UUID]


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, Field(min_length=3, max_length=300)]


class IntakeAccepted(BaseModel):
    id: uuid.UUID
    status: IntakeStatus
    duplicate: bool = Field(description="True when this external_id was already received.")

import uuid
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _upper_strip(value: str) -> str:
    return value.strip().upper()


def _strip(value: str) -> str:
    return " ".join(value.split())


ClassName = Annotated[str, AfterValidator(_strip), Field(min_length=1, max_length=20)]
Section = Annotated[str, AfterValidator(_upper_strip), Field(min_length=1, max_length=10)]
SubjectCode = Annotated[str, AfterValidator(_upper_strip), Field(pattern=r"^[A-Z0-9_-]{1,20}$")]


class ClassIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ClassName
    section: Section | None = None
    display_order: Annotated[int, Field(ge=0, le=1000)] = 0
    session_id: uuid.UUID | None = None


class ClassPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ClassName | None = None
    section: Section | None = None
    display_order: Annotated[int, Field(ge=0, le=1000)] | None = None


class SubjectBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str


class ClassOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    session_id: uuid.UUID
    name: str
    section: str | None
    label: str
    display_order: int
    subjects: list[SubjectBrief] = Field(default_factory=list)
    student_count: int = 0


class SubjectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, AfterValidator(_strip), Field(min_length=1, max_length=60)]
    code: SubjectCode


class SubjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, AfterValidator(_strip), Field(min_length=1, max_length=60)] | None = None


class ClassSubjectsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_ids: list[uuid.UUID] = Field(max_length=50)


class AssignmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teacher_user_id: uuid.UUID
    class_id: uuid.UUID
    subject_id: uuid.UUID | None = None
    is_class_teacher: bool = False


class AssignmentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_class_teacher: bool


class AssignmentOut(BaseModel):
    id: uuid.UUID
    teacher_user_id: uuid.UUID
    teacher_name: str
    class_id: uuid.UUID
    class_label: str
    subject_id: uuid.UUID | None
    subject_name: str | None
    is_class_teacher: bool

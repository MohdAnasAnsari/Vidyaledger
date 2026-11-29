import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.fees.models import DueStatus, FeeScope

Paise = Annotated[int, Field(ge=0, le=100_000_000)]  # up to ₹10 lakh per month
MonthStr = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def _first_of_month(value: date) -> date:
    if value.day != 1:
        raise ValueError("Use the first day of the month")
    return value


class FeeItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: uuid.UUID
    scope: FeeScope
    subject_id: uuid.UUID | None = None
    name: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    monthly_amount_paise: Paise
    effective_from_month: date
    # Changing an amount: the replaced item is closed the month before this one starts.
    replaces_id: uuid.UUID | None = None

    _first = field_validator("effective_from_month")(_first_of_month)


class FeeItemClose(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_to_month: date

    _first = field_validator("effective_to_month")(_first_of_month)


class FeeItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    class_id: uuid.UUID
    scope: FeeScope
    subject_id: uuid.UUID | None
    name: str
    monthly_amount_paise: int
    effective_from_month: date
    effective_to_month: date | None
    is_active: bool


class DueLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    description: str
    amount_paise: int


class DueOut(BaseModel):
    id: uuid.UUID
    month: date
    computed_amount_paise: int
    final_amount_paise: int
    paid_amount_paise: int
    outstanding_paise: int
    status: DueStatus
    override_reason: str | None
    overridden_at: datetime | None
    lines: list[DueLineOut]


class LedgerOut(BaseModel):
    student_id: uuid.UUID
    dues: list[DueOut]
    total_pending_paise: int
    credit_paise: int
    missing_months: list[str] = Field(
        description="Months since joining with no due yet (backdated joins): use "
        "'Generate from join month'."
    )


class OverrideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    final_amount_paise: Paise
    reason: Annotated[str, Field(min_length=3, max_length=300)]


class GenerateResult(BaseModel):
    month: str
    created: int

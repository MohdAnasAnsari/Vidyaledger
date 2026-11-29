import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.modules.payments.models import AllocationSource, PaymentMode, PaymentStatus

MonthStr = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


class PaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_paise: Annotated[int, Field(gt=0, le=1_000_000_000)]
    paid_on: date
    mode: PaymentMode = PaymentMode.CASH
    reference: Annotated[str, Field(max_length=80)] | None = None
    note: Annotated[str, Field(max_length=300)] | None = None
    # Pay these months only (YYYY-MM). Default: oldest unpaid first (FIFO).
    months: list[MonthStr] | None = Field(default=None, max_length=24)
    # Typo guard: needed when the amount is more than 10x the total pending (brief §8.4).
    confirm_large_amount: bool = False


class VoidIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, Field(min_length=3, max_length=300)]


class AllocationOut(BaseModel):
    month: date
    amount_paise: int
    source: AllocationSource


class InvoiceBrief(BaseModel):
    id: uuid.UUID
    invoice_no: str
    status: str
    pdf_ready: bool


class PaymentOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    amount_paise: int
    mode: PaymentMode
    paid_on: date
    reference: str | None
    note: str | None
    status: PaymentStatus
    recorded_by_name: str | None
    created_at: datetime
    void_reason: str | None
    voided_at: datetime | None
    allocations: list[AllocationOut]
    unallocated_paise: int
    invoice: InvoiceBrief | None

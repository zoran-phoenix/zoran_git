from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class UsageView(BaseModel):
    id: UUID
    request_id: UUID
    month: str
    status: str
    provider: str
    model: str
    estimated_input_tokens: int
    max_output_tokens: int
    input_tokens: int | None
    output_tokens: int | None
    input_price: Decimal
    output_price: Decimal
    reserved: Decimal
    spent_estimate: Decimal
    created_at: datetime


class ReservationView(BaseModel):
    id: UUID | None
    month: str
    is_approved: bool
    reserved: Decimal
    pause_reason: str | None
    usage: UsageView | None


class UsageSummary(BaseModel):
    month: str
    limit: Decimal
    spent_estimate: Decimal
    reserved: Decimal
    remaining: Decimal
    pause_reason: str | None
    calls: list[UsageView]

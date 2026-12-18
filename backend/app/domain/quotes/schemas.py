from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PackageQuote(BaseModel):
    package_id: UUID
    reference: str
    actual_weight_kg: Decimal
    volumetric_weight_kg: Decimal
    chargeable_weight_kg: Decimal
    basis: str
    first_fee: Decimal
    additional_steps: int
    additional_fee: Decimal
    handling_fee: Decimal
    total: Decimal
    reasons: list[str]


class QuoteCalculation(BaseModel):
    channel_id: str
    channel_name: str
    days_min: int
    days_max: int
    divisor: int
    packages: list[PackageQuote]
    total: Decimal
    eligible: bool
    reasons: list[str]

    @property
    def package_fees(self) -> list[Decimal]:
        return [p.total for p in self.packages]


class QuoteSelectionView(BaseModel):
    quote_id: UUID
    channel_id: str
    input_version: int
    selected_at: datetime
    stale: bool


class QuoteSnapshotView(BaseModel):
    id: UUID
    shipment_id: UUID
    shipment_version: int
    input_version: int
    input_signature: str
    rule_version: str
    currency: Literal["CNY"] = "CNY"
    goods_currency: Literal["USD"] = "USD"
    simulated: Literal[True] = True
    created_at: datetime
    calculations: list[QuoteCalculation]
    recommended_channel_id: str | None
    stale: bool
    selection: QuoteSelectionView | None


class SelectQuoteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(strict=True, gt=0)
    channel_id: str

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.shipments.schemas import Positive, Text


class ChangeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def explicit_values(self):
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("修改值不能为空")
        return self


class ItemChange(ChangeInput):
    name_cn: Text | None = None
    name_en: Text | None = None
    unit: Text | None = None
    quantity: Positive | None = None
    unit_price: Positive | None = None


class DimensionsChange(ChangeInput):
    length_cm: Positive | None = None
    width_cm: Positive | None = None
    height_cm: Positive | None = None
    actual_weight_kg: Positive | None = None


class ShipmentChange(ChangeInput):
    kind: Literal["shipment"] = "shipment"
    origin_address: Text | None = None
    origin_country: Text | None = None
    destination_address: Text | None = None
    destination_country: Text | None = None
    destination_postcode: Text | None = None
    sender: Text | None = None
    recipient: Text | None = None
    expected_days: Annotated[int, Field(strict=True, gt=0)] | None = None
    cargo_category: Text | None = None
    trade_terms: Text | None = None
    items: dict[UUID, ItemChange] | None = None
    packages: dict[UUID, DimensionsChange] | None = None
    # Existing allocation IDs select rows; neither IDs nor relationships are editable.
    allocations: dict[UUID, Positive] | None = None


class PackageChange(DimensionsChange):
    kind: Literal["package"] = "package"


class DocumentFieldChange(ChangeInput):
    raw_value: Annotated[str, Field(min_length=1)]
    unit: str | None = None

    @model_validator(mode="after")
    def explicit_values(self):
        # Explicit null removes a unit; raw values must always be present.
        return self


class DocumentChange(ChangeInput):
    kind: Literal["document"] = "document"
    revision_id: UUID
    fields: dict[str, DocumentFieldChange] = Field(default_factory=dict)
    details: dict[str, dict[str, DocumentFieldChange]] = Field(default_factory=dict)


ChangePatch = Annotated[
    ShipmentChange | PackageChange | DocumentChange, Field(discriminator="kind")
]


class PreviewRequest(ChangeInput):
    target_id: UUID
    expected_version: Annotated[int, Field(strict=True, gt=0)]
    patch: ChangePatch


class ConfirmRequest(ChangeInput):
    pending_change_id: UUID


class PendingChangeView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    target_id: UUID
    target_type: Literal["shipment", "package", "document"]
    expected_version: int
    source_revision_id: UUID | None
    old_value: dict
    new_value: dict
    invalidation: list[str]
    created_at: datetime
    expires_at: datetime


class ChangeResult(BaseModel):
    result_id: UUID
    pending_change_id: UUID
    target_id: UUID
    target_type: Literal["shipment", "package", "document"]
    version: int
    snapshot: dict
    invalidation: list[str]


class ConversationInput(ChangeInput):
    request_id: UUID


class TurnInput(ChangeInput):
    request_id: UUID
    message: str = Field(min_length=1, max_length=12000)


class BusinessAnswer(ChangeInput):
    category: Literal["business"]
    text: str = Field(min_length=1)
    citations: list[UUID]


class ScopeAnswer(ChangeInput):
    category: Literal["scope"]
    reason: Literal["external_action", "outside_task"]


class ClarificationAnswer(ChangeInput):
    category: Literal["clarification"]
    field: Literal["change_target", "change_value", "request"]


AssistantAnswer = Annotated[
    BusinessAnswer | ScopeAnswer | ClarificationAnswer, Field(discriminator="category")
]


class ToolView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    round: int
    name: str
    status: str
    arguments: dict
    result: dict | list | None
    source_versions: dict
    is_current: bool


class TurnView(BaseModel):
    id: UUID
    request_id: UUID
    message: str
    status: str
    error_category: str | None
    tool_rounds: int
    answer: str | None
    citations: list[str]
    source_versions: dict
    is_current: bool
    is_success: bool
    tools: list[ToolView]


class TurnAccepted(TurnView):
    job_id: UUID


class ConversationView(BaseModel):
    id: UUID
    shipment_id: UUID
    turns: list[TurnView]

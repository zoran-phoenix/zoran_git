from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.documents.schemas import (
    ExtractedDetail,
    ExtractedField,
    ExtractionRevisionView,
    Profile,
)
from app.domain.shipments.schemas import ShipmentView


class RevisionField(ExtractedField):
    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)
    # The service derives this from raw_value and unit; editor input is never trusted.
    normalized_value: str


class RevisionDetail(ExtractedDetail):
    model_config = ConfigDict(extra="forbid", strict=True, from_attributes=True)
    fields: dict[str, RevisionField]


class RevisionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fields: dict[str, RevisionField]
    details: list[RevisionDetail]


class ItemMatchView(BaseModel):
    id: UUID
    document_id: UUID
    revision_id: UUID
    version: int
    shipment_version: int
    shipment_signature: dict | None = None
    detail_ids: list[str]
    item_id: UUID
    confirmed: bool
    method: Literal["sku", "manual", "model"]
    rationale: str | None = None


class MatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision_id: UUID
    shipment_version: int = Field(ge=1)
    detail_ids: list[str] = Field(min_length=1)
    item_id: UUID


class SuggestionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision_id: UUID
    shipment_version: int = Field(ge=1)
    request_id: UUID


class MatchSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    detail_ids: list[str] = Field(min_length=1)
    item_id: UUID
    rationale: str = Field(min_length=1, max_length=2000)


class MatchSuggestions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suggestions: list[MatchSuggestion]


class AuditFinding(BaseModel):
    rule: str
    status: Literal[
        "difference", "needs_review", "passed", "not_applicable", "not_executed"
    ]
    severity: Literal["error", "warning", "info"]
    values: dict
    evidence: list[dict]
    explanation: str


class AuditInput(BaseModel):
    profile: Profile
    shipment: ShipmentView | None = None
    revisions: list[ExtractionRevisionView]
    matches: list[ItemMatchView] = Field(default_factory=list)
    input_versions: dict[str, int] = Field(default_factory=dict)
    rule_version: str = "audit-v1"


class AuditRunView(BaseModel):
    id: UUID
    shipment_id: UUID
    profile: Profile
    rule_version: str
    input_versions: dict[str, int]
    findings: list[AuditFinding]
    is_current: bool

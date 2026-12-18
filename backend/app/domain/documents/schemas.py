from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from app.domain.jobs.schemas import JobView

DocumentType = Literal[
    "invoice", "packing_list", "bill_of_lading", "customs_declaration"
]
Profile = Literal["small_parcel", "four_documents"]


class DocumentView(BaseModel):
    id: UUID
    shipment_id: UUID
    version: int
    profile: Profile
    document_type: DocumentType
    original_name: str
    media_type: str
    size: int
    sha256: str
    created_at: datetime
    job: JobView


# 适用字段与必填独立：装箱单无金额，提单不强制商品价格明细。
FIELD_PROFILES = {
    "bill_of_lading": {
        "required": {"document_number", "shipper", "consignee", "port_of_loading", "port_of_discharge", "package_count", "gross_weight", "container_number"},
        "optional": {"date", "description"}, "detail_required": set(), "detail_optional": {"sku", "description"},
    },
    "invoice": {
        "required": {"document_number", "date", "seller", "buyer", "currency", "trade_basis", "total_amount"},
        "optional": set(), "detail_required": {"sku", "description", "quantity", "unit", "unit_price", "line_amount"}, "detail_optional": set(),
    },
    "packing_list": {
        "required": {"document_number", "date", "shipper", "consignee", "package_count", "gross_weight", "net_weight"},
        "optional": set(), "detail_required": {"sku", "description", "quantity", "unit", "package_number", "packing_quantity"}, "detail_optional": {"length", "width", "height"},
    },
    "customs_declaration": {
        "required": {"document_number", "date", "shipper", "consignee", "currency", "trade_basis", "total_amount", "gross_weight"},
        "optional": {"port_of_loading", "port_of_discharge"}, "detail_required": {"sku", "description", "quantity", "unit", "line_amount", "hs_code"}, "detail_optional": {"unit_price"},
    },
}


class StrictView(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TokenEvidence(StrictView):
    kind: Literal["tokens"]
    page: int = Field(ge=1)
    token_ids: list[str] = Field(min_length=1)


class CellEvidence(StrictView):
    kind: Literal["cell"]
    sheet: str = Field(min_length=1)
    cell: str = Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]*$")


class UnknownEvidence(StrictView):
    kind: Literal["unknown"]
    reason: str = Field(min_length=1)


Evidence = Annotated[TokenEvidence | CellEvidence | UnknownEvidence, Field(discriminator="kind")]


class RawField(StrictView):
    raw_value: str = Field(min_length=1)
    unit: str | None
    evidence: Evidence


class RawDetail(StrictView):
    id: str = Field(min_length=1)
    fields: dict[str, RawField]


class RawStructure(StrictView):
    fields: dict[str, RawField]
    details: list[RawDetail]


class ExtractedField(StrictView):
    raw_value: str = Field(min_length=1)
    normalized_value: str = Field(min_length=1)
    unit: str | None
    evidence: Evidence
    # 当前没有可校准置信度来源，明确未知，禁止接受模型自报分数。
    confidence: None = None


class ExtractedDetail(StrictView):
    id: str = Field(min_length=1)
    fields: dict[str, ExtractedField]


class ExtractionRevisionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    document_id: UUID
    document_type: DocumentType
    document_version: int = Field(ge=1)
    version: int = Field(ge=1)
    modified_by: UUID | None
    origin: Literal["automatic", "manual"]
    fields: dict[str, ExtractedField]
    details: list[ExtractedDetail]

    @model_validator(mode="before")
    @classmethod
    def derive_raw_values(cls, payload, info: ValidationInfo):
        if info.context is RawStructure:
            from app.domain.documents.normalization import normalize_value

            groups = [payload["fields"], *(row["fields"] for row in payload["details"])]
            for fields in groups:
                for name, field in fields.items():
                    if "normalized_value" in field:
                        raise ValueError("Raw values only")
                    field["normalized_value"] = normalize_value(name, field["raw_value"], field["unit"])
        return payload

    @model_validator(mode="after")
    def validate_fields(self, info: ValidationInfo):
        from app.domain.documents.normalization import normalize_value

        profile = FIELD_PROFILES[self.document_type]
        if self.origin == "manual" and self.modified_by is None:
            raise ValueError("Manual revision requires modifier")
        groups = [(self.fields, profile["required"] | profile["optional"])]
        groups += [(detail.fields, profile["detail_required"] | profile["detail_optional"]) for detail in self.details]
        if len({d.id for d in self.details}) != len(self.details):
            raise ValueError("Duplicate detail identifiers")
        for fields, applicable in groups:
            if fields.keys() - applicable:
                raise ValueError("Field not applicable to document type")
            if info.context is RawStructure:
                continue  # Already derived from the strict source-only contract above.
            for name, field in fields.items():
                if normalize_value(name, field.raw_value, field.unit) != field.normalized_value:
                    raise ValueError("Normalized value does not match raw value")
        return self

    def review_fields(self) -> list[str]:
        unknown = [path for path, field in self._field_paths() if field.evidence.kind == "unknown"]
        # 可选明细仍需可信编码才能参与跨单证匹配。
        return unknown + [f"details/{detail.id}/sku" for detail in self.details if "sku" not in detail.fields]

    def to_evaluation(self, identifier: str, findings: list[dict]) -> dict:
        """导出评分契约；行 id 仅追踪，绝不替代缺失的商品编码。"""
        needs_review = bool(self.missing_required() or self.review_fields())

        def values(fields):
            return {name: {"value": field.raw_value, "unit": field.unit}
                    for name, field in fields.items()}

        return {"id": identifier, "origin": self.origin,
                "status": "needs_review" if needs_review else "succeeded",
                "fields": {} if needs_review else values(self.fields),
                "details": [] if needs_review else [
                    {"sku": detail.fields["sku"].normalized_value,
                     "fields": values({name: field for name, field in detail.fields.items() if name != "sku"})}
                    for detail in self.details],
                "findings": findings}

    def missing_required(self) -> list[str]:
        profile = FIELD_PROFILES[self.document_type]
        missing = sorted(profile["required"] - self.fields.keys())
        if profile["detail_required"] and not self.details:
            missing.append("details")
        for detail in self.details:
            missing.extend(f"details/{detail.id}/{name}" for name in sorted(profile["detail_required"] - detail.fields.keys()))
        return missing

    def _field_paths(self):
        yield from self.fields.items()
        for detail in self.details:
            for name, field in detail.fields.items():
                yield f"details/{detail.id}/{name}", field

    def validate_sources(self, ocr: dict | None, cells: dict[str, str]) -> None:
        """由调用边界传入真实 OCR 或已验证工作簿 cell，不接收模型虚构的坐标。"""
        tokens = {}
        if ocr is not None:
            for page in ocr["pages"]:
                for token in page["tokens"]:
                    key = (page["page"], token["id"])
                    if key in tokens:
                        raise ValueError("Ambiguous OCR token")
                    tokens[key] = token
        for _, field in self._field_paths():
            evidence = field.evidence
            if evidence.kind == "unknown":
                continue
            if evidence.kind == "tokens":
                if len(set(evidence.token_ids)) != len(evidence.token_ids):
                    raise ValueError("Repeated token reference")
                selected = []
                for token_id in evidence.token_ids:
                    token = tokens.get((evidence.page, token_id))
                    if token is None or len(token["bbox"]) != 4:
                        raise ValueError("Unresolvable token evidence")
                    selected.append(token["text"])
                source = " ".join(selected)
            else:
                key = f"{evidence.sheet}!{evidence.cell}"
                if key not in cells:
                    raise ValueError("Unresolvable cell evidence")
                source = cells[key]
            if " ".join(source.split()) != " ".join(field.raw_value.split()):
                raise ValueError("Raw value not supported by source")

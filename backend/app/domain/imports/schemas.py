from uuid import UUID

from pydantic import BaseModel


class ImportErrorView(BaseModel):
    sheet: str
    row: int
    field: str
    message: str


class ImportPreview(BaseModel):
    id: UUID
    file_hash: str
    order_count: int
    errors: list[ImportErrorView]


class ImportResult(BaseModel):
    shipment_ids: list[UUID]


class ConfirmInput(BaseModel):
    model_config = {"extra": "forbid"}
    preflight_id: UUID

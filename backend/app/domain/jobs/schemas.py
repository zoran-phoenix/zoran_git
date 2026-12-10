from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue

Stage = Literal["ocr", "structure", "audit", "draft"]
Status = Literal["pending", "running", "succeeded", "failed", "interrupted"]


class StageResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    worker_id: str = Field(min_length=1, max_length=128)
    attempt: int = Field(ge=1)
    stage: Stage
    payload: dict[str, JsonValue]


class JobView(BaseModel):
    id: UUID
    schema_version: Literal[1] = 1
    owner_id: UUID
    shipment_id: UUID
    status: Status
    stage: Stage
    input_versions: dict[str, int]
    completed_stages: list[Stage]
    stage_results: dict[str, JsonValue]
    worker_id: str | None
    attempt: int
    heartbeat: datetime | None
    created_at: datetime
    error_category: str | None
    is_current: bool


class JobEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    job_id: UUID
    owner_id: UUID
    shipment_id: UUID
    input_versions: dict[str, int]
    stage: Stage
    payload: dict[str, JsonValue]

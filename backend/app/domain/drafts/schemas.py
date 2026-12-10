from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class ConfirmInput(Closed):
    alert_version: int = Field(strict=True, ge=1)
    tracking_version: int = Field(strict=True, ge=1)
    language: Literal["zh", "en"]


class NotificationConfirmationView(ConfirmInput):
    id: UUID
    alert_id: UUID
    shipment_id: UUID


class GenerateInput(Closed):
    request_id: UUID
    regenerate: bool = False


class EditInput(Closed):
    expected_version: int = Field(strict=True, ge=1)
    text: str = Field(min_length=1, max_length=12000)


class ModelDraft(Closed):
    language: Literal["zh", "en"]
    text: str = Field(min_length=1, max_length=12000)
    source_event_ids: list[UUID] = Field(min_length=1)
    uncertainty: bool
    simulated: Literal[True]


class DraftView(Closed):
    id: UUID
    confirmation_id: UUID
    job_id: UUID
    alert_id: UUID
    alert_version: int
    tracking_version: int
    language: Literal["zh", "en"]
    version: int
    text: str
    origin: str
    evidence: dict
    created_at: datetime
    is_current: bool
    simulated: Literal[True] = True

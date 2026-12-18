from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

EventCode = Literal[
    "dispatched",
    "in_transit",
    "clearance",
    "clearance_blocked",
    "clearance_released",
    "out_for_delivery",
    "delivery_failed",
    "delivered",
]


class EventInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    package_id: UUID
    event_time: AwareDatetime
    code: EventCode
    description: str = Field(min_length=1, max_length=500)


class EventView(EventInput):
    model_config = ConfigDict(from_attributes=True)


class AlertView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    package_id: UUID
    rule: str
    rule_version: str
    kind: Literal["reported", "suspected"]
    reason: str
    source_event_id: UUID
    quote_id: UUID | None
    channel_id: str | None
    version: int
    triggered_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    corrected_at: datetime | None
    recovery_event_id: UUID | None


class PackageTracking(BaseModel):
    package_id: UUID
    reference: str
    status: str


class TrackingView(BaseModel):
    shipment_id: UUID
    demo_now: datetime
    tracking_version: int
    rule_version: Literal["demo-v1"] = "demo-v1"
    simulated: Literal[True] = True
    delay_calculation: Literal["available", "no_selection", "stale_selection"]
    shipment_status: Literal[
        "pending", "in_transit", "partially_delivered", "delivered"
    ]
    packages: list[PackageTracking]
    events: list[EventView]
    alerts: list[AlertView]


class AdvanceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours: int = Field(strict=True, gt=0, le=720)
    request_id: UUID

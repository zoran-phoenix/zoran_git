from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import Column, DateTime, Index, text
from sqlmodel import Field, SQLModel


class TrackingClock(SQLModel, table=True):
    shipment_id: UUID = Field(
        foreign_key="shipment.id", ondelete="CASCADE", primary_key=True
    )
    demo_now: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    tracking_version: int = 1


class TrackingEvent(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    package_id: UUID = Field(foreign_key="package.id", ondelete="RESTRICT", index=True)
    event_time: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    code: str
    description: str


class TrackingAdvance(SQLModel, table=True):
    shipment_id: UUID = Field(
        foreign_key="shipment.id", ondelete="CASCADE", primary_key=True
    )
    request_id: UUID = Field(primary_key=True)
    hours: int
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class TrackingAlert(SQLModel, table=True):
    __table_args__ = (
        Index(
            "uq_trackingalert_active",
            "package_id",
            "rule",
            unique=True,
            postgresql_where=text("closed_at IS NULL AND corrected_at IS NULL"),
        ),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    package_id: UUID = Field(foreign_key="package.id", ondelete="RESTRICT")
    rule: str
    rule_version: str = "demo-v1"
    kind: str
    reason: str
    source_event_id: UUID = Field(foreign_key="trackingevent.id", ondelete="RESTRICT")
    quote_id: UUID | None = Field(default=None, foreign_key="quotesnapshot.id")
    channel_id: str | None = None
    version: int = 1
    triggered_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    updated_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    closed_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True))
    )
    recovery_event_id: UUID | None = Field(
        default=None, foreign_key="trackingevent.id", ondelete="RESTRICT"
    )
    corrected_at: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True))
    )

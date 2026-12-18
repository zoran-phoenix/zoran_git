from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


class QuoteSnapshot(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    shipment_version: int
    input_version: int
    input_signature: str
    rule_version: str
    currency: str = "CNY"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    input_data: dict = Field(sa_column=Column(JSON, nullable=False))
    calculations: list[dict] = Field(sa_column=Column(JSON, nullable=False))
    recommended_channel_id: str | None = None


class QuoteSelection(SQLModel, table=True):
    # One row per shipment, replaced atomically while holding its write lock.
    shipment_id: UUID = Field(
        foreign_key="shipment.id", ondelete="CASCADE", primary_key=True
    )
    quote_id: UUID = Field(foreign_key="quotesnapshot.id", ondelete="CASCADE")
    channel_id: str
    input_version: int
    selected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class QuoteSelectionHistory(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    quote_id: UUID = Field(
        foreign_key="quotesnapshot.id", ondelete="CASCADE", index=True
    )
    channel_id: str
    input_version: int
    selected_at: datetime

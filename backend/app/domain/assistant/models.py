from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column, DateTime
from sqlmodel import Field, SQLModel


class PendingChange(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    owner_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE")
    target_id: UUID
    target_type: str
    expected_version: int
    source_revision_id: UUID | None = None
    patch: dict = Field(sa_column=Column(JSON, nullable=False))
    old_value: dict = Field(sa_column=Column(JSON, nullable=False))
    new_value: dict = Field(sa_column=Column(JSON, nullable=False))
    invalidation: list[str] = Field(sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    expires_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    result: dict | None = Field(default=None, sa_column=Column(JSON))

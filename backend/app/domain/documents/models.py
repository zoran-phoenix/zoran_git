from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import Column, DateTime
from sqlmodel import Field, SQLModel


class Document(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    job_id: UUID = Field(foreign_key="job.id", ondelete="CASCADE", unique=True)
    version: int = 1
    profile: str
    document_type: str
    storage_key: str = Field(unique=True)
    original_name: str
    media_type: str
    size: int
    sha256: str
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

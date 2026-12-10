from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, CheckConstraint, Column, DateTime
from sqlmodel import Field, SQLModel


class Job(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','succeeded','failed','interrupted')"
        ),
        CheckConstraint("stage IN ('ocr','structure','audit','draft')"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    owner_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    schema_version: int = 1
    status: str = Field(default="pending", index=True)
    stage: str = "ocr"
    input_versions: dict = Field(sa_column=Column(JSON, nullable=False))
    payload: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    stage_results: dict = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    worker_id: str | None = None
    attempt: int = 0
    error_category: str | None = None
    heartbeat: datetime | None = Field(
        default=None, sa_column=Column(DateTime(timezone=True))
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column, DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel


class NotificationConfirmation(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "alert_id", "alert_version", "tracking_version", "language",
            "credential_version", name="uq_notification_confirmation_credential",
        ),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    owner_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE")
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE")
    alert_id: UUID = Field(foreign_key="trackingalert.id", ondelete="CASCADE")
    alert_version: int
    tracking_version: int
    credential_version: int
    language: str
    latest_job_id: UUID | None = None


class DraftRequest(SQLModel, table=True):
    owner_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", primary_key=True)
    request_id: UUID = Field(primary_key=True)
    confirmation_id: UUID = Field(
        foreign_key="notificationconfirmation.id", ondelete="CASCADE"
    )
    job_id: UUID = Field(foreign_key="job.id", ondelete="CASCADE")
    regenerate: bool


class NotificationDraft(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("job_id", "version"),)
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    confirmation_id: UUID = Field(
        foreign_key="notificationconfirmation.id", ondelete="CASCADE"
    )
    job_id: UUID = Field(foreign_key="job.id", ondelete="CASCADE")
    version: int = 1
    text: str
    origin: str = "model"
    evidence: dict = Field(sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

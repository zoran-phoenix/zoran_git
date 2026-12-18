from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column, DateTime, UniqueConstraint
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
    created_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    result: dict | None = Field(default=None, sa_column=Column(JSON))


class Conversation(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("owner_id", "request_id"),)
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    owner_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE")
    request_id: UUID
    active_turn_id: UUID | None = None


class AssistantTurn(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("conversation_id", "request_id"),)
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    conversation_id: UUID = Field(
        foreign_key="conversation.id", ondelete="CASCADE", index=True
    )
    request_id: UUID
    credential_version: int
    message: str
    status: str = "queued"
    error_category: str | None = None
    tool_rounds: int = 0
    messages: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    answer: str | None = None
    citations: list = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    source_versions: dict = Field(sa_column=Column(JSON, nullable=False))
    deadline: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )


class AssistantTool(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("turn_id", "round", "call_id"),)
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    turn_id: UUID = Field(
        foreign_key="assistantturn.id", ondelete="CASCADE", index=True
    )
    round: int
    call_id: str
    name: str
    arguments: dict = Field(sa_column=Column(JSON, nullable=False))
    status: str = "running"
    result: dict | list | None = Field(default=None, sa_column=Column(JSON))
    source_versions: dict = Field(sa_column=Column(JSON, nullable=False))

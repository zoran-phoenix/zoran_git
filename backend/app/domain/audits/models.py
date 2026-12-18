from uuid import UUID, uuid4

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


class ExtractionRevision(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("document_id", "version"),)
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    document_id: UUID = Field(foreign_key="document.id", ondelete="CASCADE", index=True)
    version: int
    snapshot: dict = Field(sa_column=Column(JSON, nullable=False))


class ItemMatch(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    document_id: UUID = Field(foreign_key="document.id", ondelete="CASCADE", index=True)
    version: int = 1
    snapshot: dict = Field(sa_column=Column(JSON, nullable=False))


class AuditRun(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    profile: str
    rule_version: str
    input_versions: dict = Field(sa_column=Column(JSON, nullable=False))
    signature: dict = Field(sa_column=Column(JSON, nullable=False))
    findings: list = Field(sa_column=Column(JSON, nullable=False))

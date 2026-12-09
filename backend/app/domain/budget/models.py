from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Column, DateTime, Numeric, UniqueConstraint
from sqlmodel import Field, SQLModel


class BudgetMonth(SQLModel, table=True):
    __table_args__ = (CheckConstraint("spent_estimate >= 0 AND reserved >= 0"),)
    month: str = Field(primary_key=True, max_length=7)
    spent_estimate: Decimal = Field(
        default=Decimal("0"), sa_column=Column(Numeric(38, 18), nullable=False)
    )
    reserved: Decimal = Field(
        default=Decimal("0"), sa_column=Column(Numeric(38, 18), nullable=False)
    )
    pause_reason: str | None = None


class UsageReservation(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("owner_id", "request_id"),
        CheckConstraint("estimated_input_tokens > 0 AND max_output_tokens > 0"),
        CheckConstraint("reserved >= 0 AND spent_estimate >= 0"),
        CheckConstraint("status IN ('reserved', 'uncertain', 'settled')"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    owner_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    request_id: UUID
    month: str = Field(foreign_key="budgetmonth.month", index=True)
    status: str = "reserved"
    estimated_input_tokens: int
    max_output_tokens: int
    provider: str
    model: str
    endpoint: str
    timeout_seconds: int
    input_price: Decimal = Field(sa_column=Column(Numeric(24, 12), nullable=False))
    output_price: Decimal = Field(sa_column=Column(Numeric(24, 12), nullable=False))
    reserved: Decimal = Field(sa_column=Column(Numeric(38, 18), nullable=False))
    spent_estimate: Decimal = Field(
        default=Decimal("0"), sa_column=Column(Numeric(38, 18), nullable=False)
    )
    input_tokens: int | None = None
    output_tokens: int | None = None
    reconciliation_evidence: str | None = None
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )

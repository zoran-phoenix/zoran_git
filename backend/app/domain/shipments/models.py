from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column, Numeric, UniqueConstraint
from sqlmodel import Field, SQLModel


class Shipment(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("owner_id", "order_reference"),)
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    owner_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    version: int = 1
    quote_version: int = 1
    order_reference: str
    origin_address: str
    origin_country: str
    destination_address: str
    destination_country: str
    destination_postcode: str
    sender: str
    recipient: str
    expected_days: int
    cargo_category: str
    currency: str
    trade_terms: str


class ShipmentItem(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("shipment_id", "sku"),)
    id: UUID = Field(primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    sku: str
    name_cn: str
    name_en: str
    unit: str
    quantity: Decimal = Field(sa_column=Column(Numeric(), nullable=False))
    unit_price: Decimal = Field(sa_column=Column(Numeric(), nullable=False))


class Package(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("shipment_id", "reference"),)
    id: UUID = Field(primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    reference: str
    length_cm: Decimal = Field(sa_column=Column(Numeric(), nullable=False))
    width_cm: Decimal = Field(sa_column=Column(Numeric(), nullable=False))
    height_cm: Decimal = Field(sa_column=Column(Numeric(), nullable=False))
    actual_weight_kg: Decimal = Field(sa_column=Column(Numeric(), nullable=False))


class PackingAllocation(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("shipment_id", "item_id", "package_id"),)
    id: UUID = Field(primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    item_id: UUID = Field(foreign_key="shipmentitem.id", ondelete="CASCADE")
    package_id: UUID = Field(foreign_key="package.id", ondelete="CASCADE")
    quantity: Decimal = Field(sa_column=Column(Numeric(), nullable=False))


class ShipmentRevision(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("shipment_id", "version"),)
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    shipment_id: UUID = Field(foreign_key="shipment.id", ondelete="CASCADE", index=True)
    version: int
    actor_id: UUID = Field(foreign_key="user.id", ondelete="CASCADE")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    old_value: dict = Field(sa_column=Column(JSON, nullable=False))
    new_value: dict = Field(sa_column=Column(JSON, nullable=False))

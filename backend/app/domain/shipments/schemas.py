from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
Positive = Annotated[
    Decimal, Field(gt=0, allow_inf_nan=False, max_digits=24, decimal_places=8)
]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class ItemInput(InputModel):
    id: UUID
    sku: Text
    name_cn: Text
    name_en: Text
    unit: Text
    quantity: Positive
    unit_price: Positive


class PackageInput(InputModel):
    id: UUID
    reference: Text
    length_cm: Positive
    width_cm: Positive
    height_cm: Positive
    actual_weight_kg: Positive


class AllocationInput(InputModel):
    id: UUID
    item_id: UUID
    package_id: UUID
    quantity: Positive


class ShipmentInput(InputModel):
    order_reference: Text
    origin_address: Text
    origin_country: Text
    destination_address: Text
    destination_country: Text
    destination_postcode: Text
    sender: Text
    recipient: Text
    expected_days: Annotated[int, Field(strict=True, gt=0)]
    cargo_category: Text
    currency: Literal["USD"]
    trade_terms: Text
    items: Annotated[list[ItemInput], Field(min_length=1)]
    packages: Annotated[list[PackageInput], Field(min_length=1)]
    allocations: Annotated[list[AllocationInput], Field(min_length=1)]

    @model_validator(mode="after")
    def packing(self):
        errors = []

        def error(loc, message):
            errors.append(
                {
                    "type": "value_error",
                    "loc": loc,
                    "input": None,
                    "ctx": {"error": ValueError(message)},
                }
            )

        for name, keys in (
            ("items", ("id", "sku")),
            ("packages", ("id", "reference")),
            ("allocations", ("id",)),
        ):
            for key in keys:
                seen = set()
                for i, row in enumerate(getattr(self, name)):
                    value = getattr(row, key)
                    if value in seen:
                        error((name, i, key), "不能重复")
                    seen.add(value)
        items = {row.id: row for row in self.items}
        packages = {row.id for row in self.packages}
        totals = dict.fromkeys(items, Decimal(0))
        pairs = set()
        used_packages = set()
        for i, row in enumerate(self.allocations):
            if row.item_id not in items:
                error(("allocations", i, "item_id"), "请选择本任务商品")
            else:
                totals[row.item_id] += row.quantity
            if row.package_id not in packages:
                error(("allocations", i, "package_id"), "请选择本任务包裹")
            used_packages.add(row.package_id)
            pair = (row.item_id, row.package_id)
            if pair in pairs:
                error(("allocations", i, "item_id"), "同商品与包裹的装箱行不能重复")
            pairs.add(pair)
        for i, row in enumerate(self.items):
            if totals[row.id] != row.quantity:
                error(("items", i, "quantity"), "装箱合计必须等于商品数量")
        for i, row in enumerate(self.packages):
            if row.id not in used_packages:
                error(("packages", i, "reference"), "包裹必须有装箱明细")
        if errors:
            raise ValidationError.from_exception_data(self.__class__.__name__, errors)
        return self


class ShipmentUpdate(ShipmentInput):
    expected_version: Annotated[int, Field(strict=True, gt=0)]


class AllocationView(AllocationInput):
    sku: str


class ShipmentView(ShipmentInput):
    id: UUID
    owner_id: UUID
    version: int
    quote_version: int
    allocations: list[AllocationView]
    total_amount: Decimal


class RevisionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    version: int
    actor_id: UUID
    created_at: datetime
    old_value: dict
    new_value: dict

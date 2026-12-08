from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlmodel import Session

from app.domain.shipments.schemas import ShipmentInput, ShipmentView
from app.domain.shipments.service import create_shipment
from app.models import User


def copy_case(session: Session, actor: User, case_id: str) -> ShipmentView:
    if case_id != "small-parcel":
        raise HTTPException(404, "案例不存在")
    source = Path(__file__).resolve().parents[4] / "samples/cases/small-parcel.json"
    data = ShipmentInput.model_validate_json(source.read_text(encoding="utf-8"))
    data.order_reference = f"SYNTHETIC-{uuid4()}"
    item_ids = {row.id: uuid4() for row in data.items}
    package_ids = {row.id: uuid4() for row in data.packages}
    for row in data.items:
        row.id = item_ids[row.id]
    for row in data.packages:
        row.id = package_ids[row.id]
    for row in data.allocations:
        row.id = uuid4()
        row.item_id = item_ids[row.item_id]
        row.package_id = package_ids[row.package_id]
    return create_shipment(session, actor, data)

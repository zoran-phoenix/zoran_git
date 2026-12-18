import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlmodel import Session

from app.domain.shipments.schemas import ShipmentInput, ShipmentView
from app.domain.shipments.service import create_shipment
from app.models import User


def copy_case(session: Session, actor: User, case_id: str) -> ShipmentView:
    if case_id not in {
        "small-parcel",
        "four-documents",
        "normal",
        "delayed",
        "clearance-blocked",
        "delivery-failed",
    }:
        raise HTTPException(404, "案例不存在")
    source = Path(__file__).resolve().parents[4] / f"samples/cases/{case_id}.json"
    raw = json.loads(source.read_text(encoding="utf-8"))
    data = ShipmentInput.model_validate(
        raw if case_id in {"small-parcel", "four-documents"} else raw["shipment"]
    )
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
    shipment = create_shipment(session, actor, data, commit_now=False)
    if case_id not in {"small-parcel", "four-documents"}:
        from app.domain.tracking.models import TrackingClock, TrackingEvent
        from app.domain.tracking.schemas import EventInput

        clock = session.get(TrackingClock, shipment.id)
        clock.demo_now = datetime.fromisoformat(raw["demo_now"]).astimezone(UTC)
        session.add(clock)
        for event in raw["events"]:
            original = EventInput.model_validate(event)
            session.add(
                TrackingEvent(
                    shipment_id=shipment.id,
                    **original.model_dump(exclude={"id", "package_id"}),
                    id=uuid4(),
                    package_id=package_ids[original.package_id],
                )
            )
    session.commit()
    return shipment

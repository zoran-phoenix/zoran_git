"""Insert a late scan through the trusted service for the Task6 browser test."""

import sys
from datetime import timedelta
from uuid import UUID, uuid4

from sqlmodel import Session, select

from app.core.db import engine
from app.domain.shipments.models import Shipment
from app.domain.tracking.models import TrackingEvent
from app.domain.tracking.schemas import EventInput
from app.domain.tracking.service import record_events
from app.models import User

with Session(engine) as session:
    shipment = session.get(Shipment, UUID(sys.argv[1]))
    actor = session.get(User, shipment.owner_id)
    dispatch = session.exec(
        select(TrackingEvent).where(
            TrackingEvent.shipment_id == shipment.id,
            TrackingEvent.code == "dispatched",
        )
    ).first()
    view = record_events(
        session,
        actor,
        shipment.id,
        [
            EventInput(
                id=uuid4(),
                package_id=dispatch.package_id,
                event_time=dispatch.event_time + timedelta(days=1),
                code="in_transit",
                description="第二轮浏览器补录第一天扫描",
            )
        ],
    )
    assert any(a.corrected_at is not None for a in view.alerts)
    assert all(
        a.closed_at is None or a.closed_at >= a.triggered_at for a in view.alerts
    )
    print("VERIFIED: real late scan retained corrected history without false recovery")  # noqa: T201

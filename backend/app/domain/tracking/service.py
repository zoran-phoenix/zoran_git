from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlmodel import Session, select

from app.domain.quotes.models import QuoteSelection, QuoteSnapshot
from app.domain.quotes.service import snapshot_view
from app.domain.shipments.models import Package
from app.domain.shipments.service import owned_shipment
from app.domain.tracking.models import (
    TrackingAdvance,
    TrackingAlert,
    TrackingClock,
    TrackingEvent,
)
from app.domain.tracking.rules import conditions
from app.domain.tracking.schemas import (
    AdvanceInput,
    AlertView,
    EventInput,
    EventView,
    PackageTracking,
    TrackingView,
)
from app.models import User


def selected_channel(session, shipment):
    selection = session.get(QuoteSelection, shipment.id, populate_existing=True)
    if selection is None:
        return "no_selection", None, None
    snapshot = session.get(QuoteSnapshot, selection.quote_id, populate_existing=True)
    current = snapshot_view(session, shipment, snapshot)
    if current.stale or selection.input_version != shipment.quote_version:
        return "stale_selection", None, selection
    channel = next(
        q for q in current.calculations if q.channel_id == selection.channel_id
    )
    return "available", channel.days_max, selection


def visible_events(session, shipment_id, now):
    return session.exec(
        select(TrackingEvent)
        .where(
            TrackingEvent.shipment_id == shipment_id, TrackingEvent.event_time <= now
        )
        .order_by(TrackingEvent.event_time, TrackingEvent.id)
    ).all()


def tracking_view(session, shipment):
    clock = session.get(TrackingClock, shipment.id, populate_existing=True)
    events = visible_events(session, shipment.id, clock.demo_now)
    packages = session.exec(
        select(Package).where(Package.shipment_id == shipment.id).order_by(Package.id)
    ).all()
    states = []
    for package in packages:
        own = [e for e in events if e.package_id == package.id]
        status = (
            "delivered"
            if any(e.code == "delivered" for e in own)
            else own[-1].code
            if own
            else "pending"
        )
        states.append(
            PackageTracking(
                package_id=package.id, reference=package.reference, status=status
            )
        )
    delivered = sum(p.status == "delivered" for p in states)
    status = (
        "delivered"
        if delivered == len(states)
        else "partially_delivered"
        if delivered
        else "in_transit"
        if events
        else "pending"
    )
    alerts = session.exec(
        select(TrackingAlert)
        .where(TrackingAlert.shipment_id == shipment.id)
        .order_by(TrackingAlert.triggered_at, TrackingAlert.id)
    ).all()
    return TrackingView(
        shipment_id=shipment.id,
        demo_now=clock.demo_now,
        tracking_version=clock.tracking_version,
        delay_calculation=selected_channel(session, shipment)[0],
        shipment_status=status,
        packages=states,
        events=[EventView.model_validate(e) for e in events],
        alerts=[AlertView.model_validate(a) for a in alerts],
    )


def get_tracking(session: Session, actor: User, shipment_id: UUID) -> TrackingView:
    return tracking_view(session, owned_shipment(session, actor, shipment_id))


def reconcile(session, shipment, now, events, days_max, selection):
    packages = session.exec(
        select(Package).where(Package.shipment_id == shipment.id)
    ).all()
    for package in packages:
        own = [e for e in events if e.package_id == package.id and e.event_time <= now]
        wanted = conditions(own, now, days_max)
        current = session.exec(
            select(TrackingAlert).where(
                TrackingAlert.package_id == package.id,
                TrackingAlert.closed_at.is_(None),
            )
        ).all()
        existing = {a.rule: a for a in current}
        delivered = any(e.code == "delivered" for e in own)
        for alert in current:
            # A stale/missing quote is unknown, never proof that an old delay recovered.
            if alert.rule == "delay" and days_max is None and not delivered:
                continue
            if alert.rule not in wanted:
                alert.closed_at = now
                alert.recovery_event_id = own[-1].id if own else None
            alert.updated_at = now
            alert.version += 1
            session.add(alert)
        session.flush()
        for rule, (kind, reason, source, triggered_at) in wanted.items():
            if rule in existing:
                continue
            session.add(
                TrackingAlert(
                    shipment_id=shipment.id,
                    package_id=package.id,
                    rule=rule,
                    kind=kind,
                    reason=reason,
                    source_event_id=source.id,
                    triggered_at=triggered_at,
                    updated_at=now,
                    quote_id=selection.quote_id if rule == "delay" else None,
                    channel_id=selection.channel_id if rule == "delay" else None,
                )
            )
        session.flush()


def advance_demo(
    session: Session, actor: User, shipment_id: UUID, hours: int, request_id: UUID
) -> TrackingView:
    try:
        data = AdvanceInput(hours=hours, request_id=request_id)
    except ValidationError:
        raise HTTPException(422, "推进小时数必须是1至720的整数，request_id必须为UUID")
    shipment = owned_shipment(session, actor, shipment_id, lock=True)
    previous = session.get(TrackingAdvance, (shipment_id, data.request_id))
    if previous is not None:
        if previous.hours != hours:
            raise HTTPException(409, "同一request_id不能更改推进小时数")
        result = tracking_view(session, shipment)
        session.commit()
        return result
    clock = session.get(TrackingClock, shipment.id, populate_existing=True)
    target = clock.demo_now + timedelta(hours=hours)
    events = visible_events(session, shipment.id, target)
    _, days_max, selection = selected_channel(session, shipment)
    # Visit each boundary so a large step cannot erase an intermediate incident.
    checkpoints = {target}
    for event in events:
        for point in (
            event.event_time - timedelta(microseconds=1),
            event.event_time,
            event.event_time + timedelta(hours=72, microseconds=1),
        ):
            if clock.demo_now < point <= target:
                checkpoints.add(point)
        if event.code == "dispatched" and days_max is not None:
            point = event.event_time + timedelta(days=days_max, microseconds=1)
            if clock.demo_now < point <= target:
                checkpoints.add(point)
    for point in sorted(checkpoints):
        reconcile(session, shipment, point, events, days_max, selection)
    clock.demo_now = target
    clock.tracking_version += 1
    session.add(clock)
    session.add(
        TrackingAdvance(shipment_id=shipment_id, request_id=request_id, hours=hours)
    )
    session.flush()
    result = tracking_view(session, shipment)
    session.commit()
    return result


def record_events(
    session: Session, actor: User, shipment_id: UUID, events: list[EventInput]
) -> TrackingView:
    """Trusted simulator/tool service; no public route to inject carrier facts."""
    shipment = owned_shipment(session, actor, shipment_id, lock=True)
    packages = {
        p.id
        for p in session.exec(
            select(Package).where(Package.shipment_id == shipment.id)
        ).all()
    }
    added = False
    for item in events:
        data = EventInput.model_validate(item.model_dump())
        if data.package_id not in packages:
            raise HTTPException(422, "事件必须属于本任务现有包裹")
        existing = session.get(TrackingEvent, data.id)
        if existing is not None:
            if existing.shipment_id != shipment.id or EventView.model_validate(
                existing
            ) != EventView(**data.model_dump()):
                raise HTTPException(409, "event_id已存在，不能重写历史")
            continue
        session.add(
            TrackingEvent(
                shipment_id=shipment.id,
                **data.model_dump(),
            )
        )
        session.flush()
        added = True
    if not added:
        result = tracking_view(session, shipment)
        session.commit()
        return result
    clock = session.get(TrackingClock, shipment.id)
    _, days_max, selection = selected_channel(session, shipment)
    reconcile(
        session,
        shipment,
        clock.demo_now,
        visible_events(session, shipment.id, clock.demo_now),
        days_max,
        selection,
    )
    clock.tracking_version += 1
    session.add(clock)
    session.flush()
    result = tracking_view(session, shipment)
    session.commit()
    return result

from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlmodel import Session, select

from app.domain.quotes.models import (
    QuoteSelection,
    QuoteSelectionHistory,
    QuoteSnapshot,
)
from app.domain.quotes.rules import (
    RULE_VERSION,
    calculate_quotes,
    input_signature,
    recommend,
)
from app.domain.quotes.schemas import QuoteSelectionView, QuoteSnapshotView
from app.domain.shipments.service import check_actor, owned_shipment, view
from app.models import User


def snapshot_view(
    session: Session, shipment, snapshot: QuoteSnapshot
) -> QuoteSnapshotView:
    stale = (
        snapshot.input_version != shipment.quote_version
        or snapshot.rule_version != RULE_VERSION
        or snapshot.input_signature != input_signature(view(session, shipment))
    )
    selection = session.get(QuoteSelection, shipment.id, populate_existing=True)
    selected = None
    historical = session.exec(
        select(QuoteSelectionHistory)
        .where(QuoteSelectionHistory.quote_id == snapshot.id)
        .order_by(QuoteSelectionHistory.selected_at.desc(), QuoteSelectionHistory.id)
    ).first()
    if historical is not None:
        selected = QuoteSelectionView(
            **historical.model_dump(),
            stale=stale or selection is None or selection.quote_id != snapshot.id,
        )
    return QuoteSnapshotView(**snapshot.model_dump(), stale=stale, selection=selected)


def create_quote(session: Session, actor: User, shipment_id: UUID) -> QuoteSnapshotView:
    shipment = owned_shipment(session, actor, shipment_id, lock=True)
    data = view(session, shipment)
    calculations = calculate_quotes(data)
    recommended = recommend(calculations)
    snapshot = QuoteSnapshot(
        shipment_id=shipment.id,
        shipment_version=shipment.version,
        input_version=shipment.quote_version,
        input_signature=input_signature(data),
        rule_version=RULE_VERSION,
        input_data=data.model_dump(mode="json"),
        calculations=[q.model_dump(mode="json") for q in calculations],
        recommended_channel_id=recommended.channel_id if recommended else None,
    )
    session.add(snapshot)
    session.flush()
    result = snapshot_view(session, shipment, snapshot)
    session.commit()
    return result


def get_quotes(
    session: Session, actor: User, shipment_id: UUID
) -> list[QuoteSnapshotView]:
    shipment = owned_shipment(session, actor, shipment_id)
    snapshots = session.exec(
        select(QuoteSnapshot)
        .where(QuoteSnapshot.shipment_id == shipment.id)
        .order_by(QuoteSnapshot.created_at.desc(), QuoteSnapshot.id)
    ).all()
    return [snapshot_view(session, shipment, snapshot) for snapshot in snapshots]


def select_quote(
    session: Session,
    actor: User,
    quote_id: UUID,
    expected_version: int,
    channel_id: str,
) -> QuoteSelectionView:
    check_actor(session, actor, lock=True)
    # Resolve only an owned parent; admins have no alternate access path.
    from app.domain.shipments.models import Shipment

    shipment_id = session.exec(
        select(QuoteSnapshot.shipment_id)
        .join(Shipment)
        .where(QuoteSnapshot.id == quote_id, Shipment.owner_id == actor.id)
    ).first()
    if shipment_id is None:
        raise HTTPException(404, "报价不存在")
    shipment = owned_shipment(session, actor, shipment_id, lock=True)
    snapshot = session.get(QuoteSnapshot, quote_id, populate_existing=True)
    current = snapshot_view(session, shipment, snapshot)
    if current.stale or expected_version != shipment.quote_version:
        raise HTTPException(409, "报价已过期，请重新报价")
    channel = next(
        (q for q in current.calculations if q.channel_id == channel_id), None
    )
    if channel is None or not channel.eligible:
        raise HTTPException(422, "该渠道不符合整票要求，不能选择")
    selection = session.get(QuoteSelection, shipment.id, populate_existing=True)
    if selection is None:
        selection = QuoteSelection(
            shipment_id=shipment.id,
            quote_id=quote_id,
            channel_id=channel_id,
            input_version=shipment.quote_version,
        )
    else:
        selection.quote_id = quote_id
        selection.channel_id = channel_id
        selection.input_version = shipment.quote_version
        selection.selected_at = datetime.now(UTC)
    session.add(selection)
    session.add(QuoteSelectionHistory(**selection.model_dump()))
    result = QuoteSelectionView(**selection.model_dump(), stale=False)
    session.commit()
    return result

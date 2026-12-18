from uuid import UUID

from fastapi import APIRouter

from app.api.deps import BusinessUser, SessionDep
from app.domain.quotes import service
from app.domain.quotes.schemas import (
    QuoteSelectionView,
    QuoteSnapshotView,
    SelectQuoteInput,
)

router = APIRouter(tags=["quotes"])


@router.post(
    "/shipments/{shipment_id}/quotes", response_model=QuoteSnapshotView, status_code=201
)
def create_quote(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return service.create_quote(session, actor, shipment_id)


@router.get("/shipments/{shipment_id}/quotes", response_model=list[QuoteSnapshotView])
def get_quotes(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return service.get_quotes(session, actor, shipment_id)


@router.post("/quotes/{quote_id}/selection", response_model=QuoteSelectionView)
def select_quote(
    session: SessionDep, actor: BusinessUser, quote_id: UUID, data: SelectQuoteInput
):
    return service.select_quote(
        session, actor, quote_id, data.expected_version, data.channel_id
    )

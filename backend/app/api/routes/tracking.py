from uuid import UUID

from fastapi import APIRouter

from app.api.deps import BusinessUser, SessionDep
from app.domain.tracking import service
from app.domain.tracking.schemas import AdvanceInput, TrackingView

router = APIRouter(tags=["tracking"])


@router.get("/shipments/{shipment_id}/tracking", response_model=TrackingView)
def get_tracking(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return service.get_tracking(session, actor, shipment_id)


@router.post("/shipments/{shipment_id}/tracking/advance", response_model=TrackingView)
def advance_demo(
    session: SessionDep, actor: BusinessUser, shipment_id: UUID, data: AdvanceInput
):
    return service.advance_demo(
        session, actor, shipment_id, data.hours, data.request_id
    )

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import BusinessUser, SessionDep
from app.domain.shipments import service
from app.domain.shipments.cases import copy_case
from app.domain.shipments.schemas import (
    RevisionView,
    ShipmentInput,
    ShipmentUpdate,
    ShipmentView,
)

router = APIRouter(prefix="/shipments", tags=["shipments"])


@router.post("/cases/{case_id}/copy", response_model=ShipmentView, status_code=201)
def copy_shipment_case(session: SessionDep, actor: BusinessUser, case_id: str):
    return copy_case(session, actor, case_id)


@router.post("/", response_model=ShipmentView, status_code=201)
def create_shipment(session: SessionDep, actor: BusinessUser, data: ShipmentInput):
    return service.create_shipment(session, actor, data)


@router.get("/", response_model=list[ShipmentView])
def list_shipments(session: SessionDep, actor: BusinessUser):
    return service.list_shipments(session, actor)


@router.get("/{shipment_id}", response_model=ShipmentView)
def get_shipment(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return service.get_shipment(session, actor, shipment_id)


@router.put("/{shipment_id}", response_model=ShipmentView)
def update_shipment(
    session: SessionDep, actor: BusinessUser, shipment_id: UUID, data: ShipmentUpdate
):
    return service.update_shipment(
        session,
        actor,
        shipment_id,
        data.expected_version,
        ShipmentInput(**data.model_dump(exclude={"expected_version"})),
    )


@router.get("/{shipment_id}/revisions", response_model=list[RevisionView])
def shipment_history(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return service.shipment_history(session, actor, shipment_id)

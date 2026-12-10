from uuid import UUID

from fastapi import APIRouter

from app.api.deps import BusinessUser, SessionDep
from app.domain.drafts import service
from app.domain.drafts.schemas import (
    ConfirmInput,
    DraftView,
    EditInput,
    GenerateInput,
    NotificationConfirmationView,
)
from app.domain.jobs.schemas import JobView

router = APIRouter(prefix="/drafts", tags=["drafts"])


@router.post("/alerts/{alert_id}/confirm", response_model=NotificationConfirmationView)
def confirm_notification(
    session: SessionDep, actor: BusinessUser, alert_id: UUID, body: ConfirmInput
):
    return service.confirm_notification(session, actor, alert_id, **body.model_dump())


@router.post(
    "/confirmations/{confirmation_id}/generate", response_model=JobView, status_code=202
)
def request_draft(
    session: SessionDep, actor: BusinessUser, confirmation_id: UUID, body: GenerateInput
):
    return service.request_draft(session, actor, confirmation_id, **body.model_dump())


@router.get("/shipments/{shipment_id}", response_model=list[DraftView])
def list_drafts(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return service.list_drafts(session, actor, shipment_id)


@router.post("/{draft_id}/edit", response_model=DraftView)
def edit_draft(
    session: SessionDep, actor: BusinessUser, draft_id: UUID, body: EditInput
):
    return service.edit_draft(session, actor, draft_id, **body.model_dump())

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import BusinessUser, SessionDep
from app.domain.audits import service
from app.domain.audits.schemas import (
    AuditRunView,
    ItemMatchView,
    MatchInput,
    RevisionPatch,
    SuggestionInput,
)
from app.domain.documents.schemas import ExtractionRevisionView, Profile

router = APIRouter(prefix="/audits", tags=["audits"])


class RevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    patch: RevisionPatch


class ConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)


@router.post("/shipments/{shipment_id}", response_model=AuditRunView)
def run_document_audit(
    session: SessionDep,
    actor: BusinessUser,
    shipment_id: UUID,
    profile: Profile = "small_parcel",
):
    return service.create_audit(session, actor, shipment_id, profile)


@router.get("/shipments/{shipment_id}", response_model=list[AuditRunView])
def read_audits(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return service.list_audits(session, actor, shipment_id)


@router.get("/shipments/{shipment_id}/matches", response_model=list[ItemMatchView])
def read_matches(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return service.list_matches(session, actor, shipment_id)


@router.get(
    "/documents/{document_id}/revisions", response_model=list[ExtractionRevisionView]
)
def read_revisions(session: SessionDep, actor: BusinessUser, document_id: UUID):
    return service.revisions(session, actor, document_id)


@router.post(
    "/documents/{document_id}/revisions", response_model=ExtractionRevisionView
)
def save_document_revision(
    session: SessionDep,
    actor: BusinessUser,
    document_id: UUID,
    request: RevisionRequest,
):
    return service.save_revision(
        session, actor, document_id, request.expected_version, request.patch
    )


@router.post("/documents/{document_id}/matches", response_model=ItemMatchView)
def propose_document_match(
    session: SessionDep, actor: BusinessUser, document_id: UUID, request: MatchInput
):
    return service.propose_match(session, actor, document_id, request)


@router.post("/matches/{match_id}/confirm", response_model=ItemMatchView)
def confirm_document_match(
    session: SessionDep,
    actor: BusinessUser,
    match_id: UUID,
    request: ConfirmationRequest,
):
    return service.confirm_match(session, actor, match_id, request.expected_version)


@router.post("/documents/{document_id}/suggestions", response_model=list[ItemMatchView])
def suggest_document_matches(
    session: SessionDep,
    actor: BusinessUser,
    document_id: UUID,
    request: SuggestionInput,
):
    return service.suggest_matches(session, actor, document_id, request)


@router.get("/documents/{document_id}/evidence")
def read_evidence(session: SessionDep, actor: BusinessUser, document_id: UUID):
    return service.evidence(session, actor, document_id)

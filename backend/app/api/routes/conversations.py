from uuid import UUID

from fastapi import APIRouter, BackgroundTasks
from sqlmodel import Session

from app.api.deps import BusinessUser, SessionDep
from app.core.db import engine
from app.domain.assistant import service
from app.domain.assistant.schemas import (
    ConversationInput,
    ConversationView,
    TurnAccepted,
    TurnInput,
    TurnView,
)
from app.models import User

router = APIRouter(tags=["conversations"])


@router.get(
    "/shipments/{shipment_id}/conversations", response_model=list[ConversationView]
)
def list_conversations(session: SessionDep, actor: BusinessUser, shipment_id: UUID):
    return service.list_conversations(session, actor, shipment_id)


@router.post(
    "/shipments/{shipment_id}/conversations",
    response_model=ConversationView,
    status_code=201,
)
def create_conversation(
    session: SessionDep,
    actor: BusinessUser,
    shipment_id: UUID,
    request: ConversationInput,
):
    return service.create_conversation(session, actor, shipment_id, request.request_id)


@router.get("/conversations/{conversation_id}", response_model=ConversationView)
def read_conversation(session: SessionDep, actor: BusinessUser, conversation_id: UUID):
    return service.read_conversation(session, actor, conversation_id)


def dispatch(actor_id, credential_version, conversation_id, turn_id):
    with Session(engine) as session:
        actor = session.get(User, actor_id)
        if actor is None:
            return
        actor = User(id=actor.id, credential_version=credential_version)
        try:
            service.execute_turn(session, actor, conversation_id, turn_id)
        except Exception:
            # Background boundary: never auto-replay; persisted deadline exposes interruption.
            session.rollback()


@router.post(
    "/conversations/{conversation_id}/turns", response_model=TurnAccepted, status_code=202
)
def create_turn(
    session: SessionDep,
    actor: BusinessUser,
    conversation_id: UUID,
    request: TurnInput,
    background: BackgroundTasks,
):
    conversation = service.read_conversation(session, actor, conversation_id)
    turn = service.enqueue_turn(
        session,
        actor,
        conversation_id,
        conversation.shipment_id,
        request.message,
        request.request_id,
    )
    if turn.status == "queued":
        background.add_task(
            dispatch, actor.id, actor.credential_version, conversation_id, turn.id
        )
    return TurnAccepted(**turn.model_dump(), job_id=turn.id)


@router.get("/conversations/{conversation_id}/turns/{turn_id}", response_model=TurnView)
def read_turn(
    session: SessionDep, actor: BusinessUser, conversation_id: UUID, turn_id: UUID
):
    from fastapi import HTTPException

    conversation = service.read_conversation(session, actor, conversation_id)
    for turn in conversation.turns:
        if turn.id == turn_id:
            return turn
    raise HTTPException(404, "轮次不存在")

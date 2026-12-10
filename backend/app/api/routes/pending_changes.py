from fastapi import APIRouter

from app.api.deps import BusinessUser, SessionDep
from app.domain.assistant.changes import confirm_change, preview_change
from app.domain.assistant.schemas import (
    ChangeResult,
    ConfirmRequest,
    PendingChangeView,
    PreviewRequest,
)

router = APIRouter(prefix="/pending-changes", tags=["pending_changes"])


@router.post("/preview", response_model=PendingChangeView)
def preview_pending_change(session: SessionDep, actor: BusinessUser, request: PreviewRequest):
    return preview_change(session, actor, request.target_id, request.expected_version, request.patch)


@router.post("/confirm", response_model=ChangeResult)
def confirm_pending_change(session: SessionDep, actor: BusinessUser, request: ConfirmRequest):
    return confirm_change(session, actor, request.pending_change_id)

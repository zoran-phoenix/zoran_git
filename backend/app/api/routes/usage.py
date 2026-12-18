from uuid import UUID

from fastapi import APIRouter

from app.api.deps import BusinessUser, SessionDep
from app.domain.budget.schemas import UsageSummary, UsageView
from app.domain.budget.service import get_reservation, get_usage

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("/", response_model=UsageSummary)
def read_usage(session: SessionDep, current_user: BusinessUser) -> UsageSummary:
    return get_usage(session, current_user)


@router.get("/{reservation_id}", response_model=UsageView)
def read_reservation(
    reservation_id: UUID, session: SessionDep, current_user: BusinessUser
) -> UsageView:
    return get_reservation(session, current_user, reservation_id)

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import BusinessUser, SessionDep
from app.domain.jobs.schemas import JobView
from app.domain.jobs.service import get_job, retry_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobView)
def read_job(session: SessionDep, actor: BusinessUser, job_id: UUID):
    return get_job(session, actor, job_id)


@router.post("/{job_id}/retry", response_model=JobView, status_code=202)
def retry_processing(session: SessionDep, actor: BusinessUser, job_id: UUID):
    return retry_job(session, actor, job_id)

import secrets
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException

from app.api.deps import BusinessUser, SessionDep
from app.core.config import settings
from app.domain.budget.gateway import WorkerExtraction, extract_job
from app.domain.jobs.schemas import JobView
from app.domain.jobs.service import get_job, retry_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/{job_id}/audit", response_model=JobView, include_in_schema=False)
def audit_document(job_id: UUID, request: WorkerExtraction, session: SessionDep,
                   x_worker_token: str | None = Header(default=None)):
    if not settings.WORKER_API_TOKEN or not x_worker_token or not secrets.compare_digest(x_worker_token, settings.WORKER_API_TOKEN):
        raise HTTPException(401, "内部 worker 认证失败")
    from app.domain.audits.service import audit_job
    return audit_job(session, job_id, request)


@router.post("/{job_id}/extract", response_model=JobView, include_in_schema=False)
def extract_document(
    job_id: UUID,
    request: WorkerExtraction,
    session: SessionDep,
    x_worker_token: str | None = Header(default=None),
):
    if (
        not settings.WORKER_API_TOKEN
        or not x_worker_token
        or not secrets.compare_digest(x_worker_token, settings.WORKER_API_TOKEN)
    ):
        raise HTTPException(401, "内部 worker 认证失败")
    return extract_job(session, job_id, request)


@router.get("/{job_id}", response_model=JobView)
def read_job(session: SessionDep, actor: BusinessUser, job_id: UUID):
    return get_job(session, actor, job_id)


@router.post("/{job_id}/retry", response_model=JobView, status_code=202)
def retry_processing(session: SessionDep, actor: BusinessUser, job_id: UUID):
    return retry_job(session, actor, job_id)


@router.post("/{job_id}/draft", response_model=JobView, include_in_schema=False)
def generate_notification(job_id: UUID, request: WorkerExtraction, session: SessionDep,
                          x_worker_token: str | None = Header(default=None)):
    if not settings.WORKER_API_TOKEN or not x_worker_token or not secrets.compare_digest(x_worker_token, settings.WORKER_API_TOKEN):
        raise HTTPException(401, "Invalid internal worker token")
    from app.domain.drafts.service import generate_job
    return generate_job(session, job_id, request)

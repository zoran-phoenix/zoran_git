from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlmodel import Session, select

from app.domain.jobs.models import Job
from app.domain.jobs.schemas import JobEnvelope, JobView, StageResult
from app.domain.shipments.models import Shipment
from app.domain.shipments.service import owned_shipment
from app.models import User

STAGES = ("ocr", "structure", "audit")
HEARTBEAT_TIMEOUT = timedelta(minutes=2)


def is_current(session: Session, job: Job) -> bool:
    from app.domain.documents.models import Document

    shipment = session.get(Shipment, job.shipment_id, populate_existing=True)
    if (
        shipment is None
        or shipment.owner_id != job.owner_id
        or shipment.version != job.input_versions["shipment"]
    ):
        return False
    if job.stage == "draft":
        from app.domain.drafts.models import NotificationConfirmation
        from app.domain.drafts.service import current
        from app.domain.tracking.models import TrackingAlert
        confirmation = session.get(NotificationConfirmation, UUID(job.payload["confirmation_id"]), populate_existing=True)
        alert = session.get(TrackingAlert, confirmation.alert_id, populate_existing=True)
        if not current(session, alert, confirmation):
            return False
    for key, version in job.input_versions.items():
        if key.startswith("document:"):
            document = session.get(
                Document, UUID(key.removeprefix("document:")), populate_existing=True
            )
            if (
                document is None
                or document.shipment_id != job.shipment_id
                or document.version != version
            ):
                return False
    return True


def view(session: Session, job: Job) -> JobView:
    session.refresh(job)
    return JobView(
        **job.model_dump(),
        completed_stages=list(job.stage_results),
        is_current=is_current(session, job),
    )


def enqueue_job(
    session: Session,
    actor: User,
    shipment_id: UUID,
    stage: str,
    input_versions: dict[str, int],
) -> JobView:
    shipment = owned_shipment(session, actor, shipment_id, lock=True)
    if (
        stage not in STAGES
        or not input_versions
        or any(type(v) is not int or v < 1 for v in input_versions.values())
    ):
        raise HTTPException(422, "作业阶段或输入版本无效")
    if input_versions.get("shipment") != shipment.version:
        raise HTTPException(409, "任务版本已变化")
    job = Job(
        owner_id=actor.id,
        shipment_id=shipment.id,
        stage=stage,
        input_versions=input_versions,
    )
    session.add(job)
    session.flush()
    if not is_current(session, job):
        raise HTTPException(409, "单证版本已变化")
    session.commit()
    return view(session, job)


def owned_job(session, actor, job_id, *, lock=False):
    candidate = session.get(Job, job_id)
    if candidate is None or candidate.owner_id != actor.id:
        raise HTTPException(404, "作业不存在")
    owned_shipment(session, actor, candidate.shipment_id, lock=lock)
    return session.get(Job, job_id, populate_existing=True, with_for_update=lock)


def expire(job: Job, now: datetime):
    if job.status == "running" and (
        job.heartbeat is None or job.heartbeat < now - HEARTBEAT_TIMEOUT
    ):
        job.status = "interrupted"
        job.error_category = "heartbeat_lost"


def interrupt_stale(session: Session):
    # This maintenance transaction only locks jobs; it never subsequently locks owners.
    jobs = session.exec(
        select(Job).where(Job.status == "running").with_for_update(skip_locked=True)
    ).all()
    for job in jobs:
        expire(job, datetime.now(UTC))
        session.add(job)
    session.commit()


def get_job(session, actor, job_id) -> JobView:
    job = owned_job(session, actor, job_id, lock=True)
    expire(job, datetime.now(UTC))
    session.add(job)
    session.commit()
    return view(session, job)


def claim_job(session: Session, worker_id: str) -> JobView | None:
    if not worker_id or len(worker_id) > 128:
        raise ValueError("Invalid worker identity")
    # Discover without locking, then acquire owner → shipment → job, as API writes do.
    candidates = session.exec(
        select(Job.id, Job.owner_id, Job.shipment_id)
        .where(Job.status == "pending")
        .order_by(Job.created_at, Job.id)
    ).all()
    for job_id, owner_id, shipment_id in candidates:
        owner = session.exec(
            select(User)
            .where(User.id == owner_id)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        ).first()
        if owner is None:
            session.rollback()
            continue
        source = session.exec(
            select(Shipment)
            .where(Shipment.id == shipment_id)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        ).first()
        if source is None:
            session.rollback()
            continue
        job = session.exec(
            select(Job)
            .where(Job.id == job_id, Job.status == "pending")
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        ).first()
        if job is None:
            session.rollback()
            continue
        if (
            not owner.is_active
            or owner.must_change_password
            or source.owner_id != owner.id
        ):
            job.status, job.error_category = "failed", "owner_inactive"
        elif not is_current(session, job):
            job.status, job.error_category = "failed", "source_changed"
        else:
            job.status, job.worker_id = "running", worker_id
            job.heartbeat = datetime.now(UTC)
            job.attempt += 1
        session.add(job)
        session.commit()
        if job.status == "running":
            return view(session, job)
    return None


def locked_execution(session, job_id, worker_id, attempt):
    candidate = session.get(Job, job_id)
    if candidate is None:
        raise HTTPException(404, "作业不存在")
    owner = session.get(
        User, candidate.owner_id, populate_existing=True, with_for_update=True
    )
    source = session.get(
        Shipment, candidate.shipment_id, populate_existing=True, with_for_update=True
    )
    job = session.get(Job, job_id, populate_existing=True, with_for_update=True)
    expire(job, datetime.now(UTC))
    if job.status != "running" or job.worker_id != worker_id or job.attempt != attempt:
        session.add(job)
        session.commit()
        raise HTTPException(409, "作业执行权已失效")
    return job, owner, source


def heartbeat_job(session, job_id, worker_id, attempt):
    job, owner, source = locked_execution(session, job_id, worker_id, attempt)
    if not owner.is_active or owner.must_change_password or source.owner_id != owner.id:
        job.status, job.error_category = "failed", "owner_inactive"
    else:
        job.heartbeat = datetime.now(UTC)
    session.add(job)
    session.commit()
    return view(session, job)


def complete_stage(session: Session, job_id: UUID, result: StageResult) -> JobView:
    job, owner, source = locked_execution(
        session, job_id, result.worker_id, result.attempt
    )
    if result.stage != job.stage:
        raise HTTPException(409, "作业阶段不匹配")
    # History survives stale inputs, but never becomes the current source revision.
    job.stage_results = {
        **job.stage_results,
        result.stage: result.model_dump(mode="json")["payload"],
    }
    if not owner.is_active or owner.must_change_password or source.owner_id != owner.id:
        job.status, job.error_category = "failed", "owner_inactive"
    elif not is_current(session, job):
        job.status, job.error_category = "failed", "source_changed"
    elif job.stage == STAGES[-1]:
        job.status = "succeeded"
    else:
        job.stage = STAGES[STAGES.index(job.stage) + 1]
        job.status = "pending"
    job.heartbeat = datetime.now(UTC)
    session.add(job)
    session.commit()
    return view(session, job)


def fail_job(session, job_id, worker_id, attempt, category):
    if category not in {
        "parse_failed",
        "model_unavailable",
        "model_timeout",
        "invalid_output",
        "budget_paused",
        "usage_unknown",
    }:
        raise ValueError("Unknown job failure category")
    job, _, _ = locked_execution(session, job_id, worker_id, attempt)
    job.status, job.error_category = "failed", category
    session.add(job)
    session.commit()
    return view(session, job)


def retry_job(session, actor, job_id) -> JobView:
    job = owned_job(session, actor, job_id, lock=True)
    expire(job, datetime.now(UTC))
    if job.stage == "draft":
        raise HTTPException(409, "Explicit regeneration required")
    if job.status not in ("failed", "interrupted"):
        raise HTTPException(409, "仅失败或中断作业可主动重试")
    if not is_current(session, job):
        raise HTTPException(409, "输入已变化，请使用当前版本创建新作业")
    remaining = [s for s in STAGES if s not in job.stage_results]
    if not remaining:
        raise HTTPException(409, "没有未完成阶段")
    job.stage, job.status, job.error_category, job.worker_id = (
        remaining[0],
        "pending",
        None,
        None,
    )
    session.add(job)
    session.commit()
    return view(session, job)


def envelope(job: Job) -> dict:
    return JobEnvelope(
        job_id=job.id,
        owner_id=job.owner_id,
        shipment_id=job.shipment_id,
        input_versions=job.input_versions,
        stage=job.stage,
        payload=job.payload,
    ).model_dump(mode="json")

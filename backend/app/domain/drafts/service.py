"""User-confirmed, durable single-attempt drafts; network I/O never holds locks."""

import json
from uuid import UUID, uuid5

import httpx
from fastapi import HTTPException
from sqlmodel import Session, select

from app.core.config import settings
from app.domain.budget import gateway
from app.domain.budget import service as budget
from app.domain.budget.models import UsageReservation
from app.domain.drafts import prompts
from app.domain.drafts.models import (
    DraftRequest,
    NotificationConfirmation,
    NotificationDraft,
)
from app.domain.drafts.schemas import (
    ConfirmInput,
    DraftView,
    EditInput,
    NotificationConfirmationView,
)
from app.domain.jobs.models import Job
from app.domain.jobs.service import expire, view
from app.domain.shipments.service import check_actor, owned_shipment
from app.domain.tracking.models import TrackingAlert, TrackingClock
from app.domain.tracking.service import tracking_view
from app.models import User


def lock_confirmation(session, actor, identifier):
    check_actor(session, actor, lock=True)
    candidate = session.get(NotificationConfirmation, identifier)
    if candidate is None or candidate.owner_id != actor.id:
        raise HTTPException(404, "确认不存在")
    shipment = owned_shipment(session, actor, candidate.shipment_id, lock=True)
    alert = session.get(
        TrackingAlert, candidate.alert_id, populate_existing=True, with_for_update=True
    )
    confirmation = session.get(
        NotificationConfirmation,
        identifier,
        populate_existing=True,
        with_for_update=True,
    )
    return shipment, alert, confirmation


def current(session, alert, confirmation):
    clock = session.get(TrackingClock, confirmation.shipment_id, populate_existing=True)
    return (
        alert is not None
        and alert.closed_at is None
        and alert.corrected_at is None
        and alert.version == confirmation.alert_version
        and clock.tracking_version == confirmation.tracking_version
    )


def confirm_notification(
    session: Session,
    actor: User,
    alert_id: UUID,
    alert_version: int,
    tracking_version: int,
    language: str,
) -> NotificationConfirmationView:
    data = ConfirmInput(
        alert_version=alert_version,
        tracking_version=tracking_version,
        language=language,
    )
    check_actor(session, actor, lock=True)
    candidate = session.get(TrackingAlert, alert_id)
    if candidate is None:
        raise HTTPException(404, "预警不存在")
    shipment = owned_shipment(session, actor, candidate.shipment_id, lock=True)
    alert = session.get(
        TrackingAlert, alert_id, populate_existing=True, with_for_update=True
    )
    row = session.exec(
        select(NotificationConfirmation).where(
            NotificationConfirmation.owner_id == actor.id,
            NotificationConfirmation.alert_id == alert_id,
            NotificationConfirmation.alert_version == alert_version,
            NotificationConfirmation.tracking_version == tracking_version,
            NotificationConfirmation.language == language,
            NotificationConfirmation.credential_version == actor.credential_version,
        )
    ).first()
    if row is None:
        row = NotificationConfirmation(
            owner_id=actor.id,
            shipment_id=shipment.id,
            alert_id=alert_id,
            credential_version=actor.credential_version,
            **data.model_dump(),
        )
    if not current(session, alert, row):
        raise HTTPException(409, "预警或轨迹已变化，请重新查看并确认")
    session.add(row)
    session.flush()
    result = NotificationConfirmationView.model_validate(row)
    session.commit()
    return result


def request_draft(
    session: Session,
    actor: User,
    confirmation_id: UUID,
    request_id: UUID,
    regenerate: bool,
):
    shipment, alert, confirmation = lock_confirmation(session, actor, confirmation_id)
    prior = session.get(DraftRequest, (actor.id, request_id))
    if prior is not None:
        if prior.confirmation_id != confirmation_id or prior.regenerate != regenerate:
            raise HTTPException(409, "请求编号已用于其他操作")
        result = view(session, session.get(Job, prior.job_id))
        session.commit()
        return result
    latest = (
        session.get(Job, confirmation.latest_job_id)
        if confirmation.latest_job_id
        else None
    )
    # Successful/failed/pending history is a fact, even if its source later expired.
    if not regenerate and latest is not None:
        job = latest
    else:
        if (
            not current(session, alert, confirmation)
            or confirmation.credential_version != actor.credential_version
        ):
            raise HTTPException(409, "确认已过期，请重新查看预警")
        if latest is not None and latest.status in {"pending", "running"}:
            raise HTTPException(409, "已有生成作业，请等待结果")
        job = Job(
            owner_id=actor.id,
            shipment_id=shipment.id,
            stage="draft",
            input_versions={
                "shipment": shipment.version,
                "tracking": confirmation.tracking_version,
                f"alert:{alert.id}": confirmation.alert_version,
            },
            payload={
                "confirmation_id": str(confirmation.id),
                "credential_version": actor.credential_version,
            },
        )
        session.add(job)
        session.flush()
        confirmation.latest_job_id = job.id
        session.add(confirmation)
    session.add(
        DraftRequest(
            owner_id=actor.id,
            request_id=request_id,
            confirmation_id=confirmation_id,
            regenerate=regenerate,
            job_id=job.id,
        )
    )
    session.commit()
    return view(session, job)


def draft_view(session, row, confirmation, alert):
    job = session.get(Job, row.job_id, populate_existing=True)
    owner = session.get(User, confirmation.owner_id, populate_existing=True)
    from app.domain.shipments.models import Shipment

    shipment = session.get(Shipment, confirmation.shipment_id, populate_existing=True)
    return DraftView(
        **row.model_dump(),
        alert_id=confirmation.alert_id,
        alert_version=confirmation.alert_version,
        tracking_version=confirmation.tracking_version,
        language=confirmation.language,
        is_current=(
            current(session, alert, confirmation)
            and job.status == "succeeded"
            and job.input_versions["shipment"] == shipment.version
            and owner.is_active
            and not owner.must_change_password
            and owner.credential_version == confirmation.credential_version
        ),
    )


def list_drafts(session, actor, shipment_id):
    owned_shipment(session, actor, shipment_id)
    rows = session.exec(
        select(NotificationDraft, NotificationConfirmation, TrackingAlert)
        .join(
            NotificationConfirmation,
            NotificationConfirmation.id == NotificationDraft.confirmation_id,
        )
        .join(TrackingAlert, TrackingAlert.id == NotificationConfirmation.alert_id)
        .where(
            NotificationConfirmation.shipment_id == shipment_id,
            NotificationConfirmation.owner_id == actor.id,
        )
        .order_by(NotificationDraft.created_at, NotificationDraft.id)
    ).all()
    result = [draft_view(session, *row) for row in rows]
    session.commit()
    return result


def edit_draft(
    session: Session, actor: User, draft_id: UUID, expected_version: int, text: str
) -> DraftView:
    data = EditInput(expected_version=expected_version, text=text)
    if not data.text.strip():
        raise HTTPException(422, "草稿不能为空")
    check_actor(session, actor, lock=True)
    candidate = session.get(NotificationDraft, draft_id)
    if candidate is None:
        raise HTTPException(404, "草稿不存在")
    _, alert, confirmation = lock_confirmation(
        session, actor, candidate.confirmation_id
    )
    row = session.get(
        NotificationDraft, draft_id, populate_existing=True, with_for_update=True
    )
    latest = session.exec(
        select(NotificationDraft)
        .where(NotificationDraft.job_id == row.job_id)
        .order_by(NotificationDraft.version.desc())
    ).first()
    if latest.id != row.id or latest.version != expected_version:
        raise HTTPException(409, "草稿已被编辑，请查看最新版本")
    saved = NotificationDraft(
        confirmation_id=row.confirmation_id,
        job_id=row.job_id,
        version=row.version + 1,
        text=data.text,
        origin="user",
        evidence=row.evidence,
    )
    session.add(saved)
    session.flush()
    result = draft_view(session, saved, confirmation, alert)
    session.commit()
    return result


def execution(session, job_id, request, *, require_current=True):
    candidate = session.get(Job, job_id)
    if candidate is None or candidate.stage != "draft":
        raise HTTPException(404, "通知作业不存在")
    actor = User(
        id=candidate.owner_id,
        credential_version=candidate.payload["credential_version"],
    )
    source, alert, confirmation = lock_confirmation(
        session, actor, UUID(candidate.payload["confirmation_id"])
    )
    job = session.get(Job, job_id, populate_existing=True, with_for_update=True)
    from datetime import UTC, datetime

    expire(job, datetime.now(UTC))
    if (
        job.status != "running"
        or job.worker_id != request.worker_id
        or job.attempt != request.attempt
    ):
        session.add(job)
        session.commit()
        raise HTTPException(409, "作业执行权已失效")
    if require_current and (
        not current(session, alert, confirmation)
        or source.version != job.input_versions["shipment"]
    ):
        raise HTTPException(409, "通知来源已变化")
    return job, actor, source, alert, confirmation


def generate_job(session, job_id, request):
    """Internal worker boundary; only a persisted lease can authorize one HTTP attempt."""
    execution(session, job_id, request, require_current=False)
    reservation_id, dispatched = None, False
    try:
        job, actor, source, alert, confirmation = execution(session, job_id, request)
        if job.payload.get("_draft_started"):
            result = view(session, job)
            session.commit()
            return result
        key = gateway.configured_key()
        tracking = tracking_view(session, source).model_dump(mode="json")
        facts = {
            "simulated": True,
            "tracking_version": tracking["tracking_version"],
            "demo_now": tracking["demo_now"],
            "alert": alert.model_dump(mode="json"),
            "events": [
                e
                for e in tracking["events"]
                if e["package_id"] == str(alert.package_id)
            ],
            "packages": [
                p
                for p in tracking["packages"]
                if p["package_id"] == str(alert.package_id)
            ],
        }
        language = confirmation.language
        serialized = json.dumps(
            prompts.build_request(facts, language),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        usage_id = uuid5(job.id, "draft")
        prior = session.exec(
            select(UsageReservation).where(
                UsageReservation.owner_id == actor.id,
                UsageReservation.request_id == usage_id,
            )
        ).first()
        if prior is not None:
            raise gateway.ModelFailure("usage_unknown")
        job.payload = {**job.payload, "_draft_started": True}
        session.add(job)
        approved = budget.reserve_usage(
            session,
            actor,
            usage_id,
            budget.estimate_input_tokens(serialized) + 1024,
            settings.MODEL_MAX_OUTPUT_TOKENS,
        )
        if not approved.is_approved:
            raise gateway.ModelFailure("budget_paused")
        reservation_id = approved.id
        execution(session, job_id, request)
        key = gateway.configured_key()
        reservation = session.get(
            UsageReservation,
            reservation_id,
            populate_existing=True,
            with_for_update=True,
        )
        if reservation.status != "reserved":
            raise gateway.ModelFailure("usage_unknown")
        reservation.status = "uncertain"
        endpoint, timeout = reservation.endpoint, reservation.timeout_seconds
        session.add(reservation)
        session.commit()  # Authorization linearizes here; no locks across the network.
        dispatched = True
        with gateway.provider_client(
            timeout=timeout, follow_redirects=False, trust_env=False
        ) as client:
            response = client.post(
                endpoint + "/chat/completions",
                content=serialized.encode(),
                headers={
                    "Authorization": "Bearer " + key,
                    "Content-Type": "application/json",
                },
            )
        try:
            envelope = response.json()
        except ValueError:
            raise gateway.ModelFailure("usage_unknown")
        usage, receipt = envelope.get("usage"), envelope.get("id")
        if (
            not isinstance(usage, dict)
            or any(
                type(usage.get(k)) is not int or not 0 <= usage[k] <= 2147483647
                for k in ("prompt_tokens", "completion_tokens")
            )
            or not isinstance(receipt, str)
            or not 0 < len(receipt.strip()) <= 200
        ):
            raise gateway.ModelFailure("usage_unknown")
        budget.reconcile_usage(
            session,
            reservation_id,
            usage["prompt_tokens"],
            usage["completion_tokens"],
            evidence=json.dumps(
                {"reservation_id": str(reservation_id), "response_id": receipt}
            ),
        )
        if response.status_code in (401, 403):
            raise gateway.ModelFailure("model_credentials")
        if response.status_code != 200:
            raise gateway.ModelFailure("model_unavailable")
        choice = envelope["choices"][0]
        if choice["finish_reason"] != "stop" or choice["message"].get("tool_calls"):
            raise gateway.ModelFailure("invalid_output")
        parsed = prompts.validate_output(choice["message"]["content"], facts, language)
        return save_result(
            session,
            job_id,
            request,
            parsed.text,
            {
                "facts": facts,
                "output": parsed.model_dump(mode="json"),
                "reservation_id": str(reservation_id),
            },
        )
    except httpx.TimeoutException:
        category = "model_timeout"
    except httpx.HTTPError:
        category = "model_unavailable"
    except gateway.ModelFailure as error:
        category = error.category
    except ValueError, KeyError, IndexError, TypeError:
        category = "invalid_output"
    except HTTPException as error:
        category = {
            401: "owner_inactive",
            403: "owner_inactive",
            409: "source_changed",
            503: "model_unavailable",
        }.get(error.status_code)
        if category is None:
            raise
    session.rollback()
    if reservation_id is not None and not dispatched:
        budget.reconcile_usage(session, reservation_id, 0, 0, evidence="not_dispatched")
    return save_result(session, job_id, request, None, None, category)


def save_result(session, job_id, request, text, evidence, category=None):
    # Retain a paid response even if identity/source/lease was revoked during I/O.
    candidate = session.get(Job, job_id)
    owner = session.get(
        User, candidate.owner_id, populate_existing=True, with_for_update=True
    )
    from app.domain.shipments.models import Shipment

    source = session.get(
        Shipment, candidate.shipment_id, populate_existing=True, with_for_update=True
    )
    confirmation_candidate = session.get(
        NotificationConfirmation, UUID(candidate.payload["confirmation_id"])
    )
    alert = session.get(
        TrackingAlert,
        confirmation_candidate.alert_id,
        populate_existing=True,
        with_for_update=True,
    )
    confirmation = session.get(
        NotificationConfirmation,
        confirmation_candidate.id,
        populate_existing=True,
        with_for_update=True,
    )
    job = session.get(Job, job_id, populate_existing=True, with_for_update=True)
    if text is not None:
        existing = session.exec(
            select(NotificationDraft).where(
                NotificationDraft.job_id == job_id, NotificationDraft.version == 1
            )
        ).first()
        if existing is None:
            saved = NotificationDraft(
                confirmation_id=confirmation.id,
                job_id=job_id,
                text=text,
                evidence=evidence,
            )
            session.add(saved)
            session.flush()
            job.stage_results = {"draft": {"draft_id": str(saved.id)}}
    from datetime import UTC, datetime

    expire(job, datetime.now(UTC))
    if (
        job.status == "running"
        and job.worker_id == request.worker_id
        and job.attempt == request.attempt
    ):
        if (
            not owner.is_active
            or owner.must_change_password
            or owner.credential_version != job.payload["credential_version"]
            or source.owner_id != owner.id
        ):
            category = "owner_inactive"
        elif (
            not current(session, alert, confirmation)
            or source.version != job.input_versions["shipment"]
        ):
            category = "source_changed"
        job.status, job.error_category = (
            ("failed", category) if category else ("succeeded", None)
        )
    session.add(job)
    session.commit()
    return view(session, job)

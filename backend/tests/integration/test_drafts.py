"""Real PG services; model HTTP is a protocol double, never semantic acceptance."""

from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlmodel import Session, select

from app.core.db import engine
from app.domain.shipments.cases import copy_case
from app.domain.tracking.service import advance_demo

pytest_plugins = ["tests.api.test_ownership"]


@pytest.mark.parametrize("generated", [False, True])
def test_password_change_requires_new_confirmation(client, db, monkeypatch, generated):
    from app import crud
    from app.domain.drafts import service
    from app.domain.drafts.models import NotificationConfirmation
    from app.models import UserCreate
    from tests.api.test_identity import login

    email, password, changed = f"{uuid4()}@example.com", str(uuid4()), str(uuid4())
    owner = crud.create_user(session=db, user_create=UserCreate(email=email, password=password))
    owner.must_change_password = False
    db.add(owner)
    db.commit()
    headers = login(client, email, password)
    shipment = copy_case(db, owner, "delayed")
    tracking = advance_demo(db, owner, shipment.id, 97, uuid4())
    alert = next(a for a in tracking.alerts if a.closed_at is None)
    path = f"/api/v1/drafts/alerts/{alert.id}/confirm"
    body = {"alert_version": alert.version, "tracking_version": tracking.tracking_version, "language": "en"}
    old = client.post(path, headers=headers, json=body).json()
    calls = protocol(monkeypatch)
    first = run_job(db, owner, service.NotificationConfirmationView.model_validate(old)) if generated else None
    old_credential = owner.credential_version
    assert client.patch("/api/v1/users/me/password", headers=headers, json={"current_password": password, "new_password": changed}).status_code == 200
    assert client.post(path, headers=headers, json=body).status_code == 401
    fresh = login(client, email, changed)
    old_generate = f"/api/v1/drafts/confirmations/{old['id']}/generate"
    assert client.post(old_generate, headers=fresh, json={"request_id": str(uuid4()), "regenerate": True}).status_code == 409
    renewed = client.post(path, headers=fresh, json=body)
    assert renewed.status_code == 200
    assert renewed.json()["id"] != old["id"]
    assert client.post(path, headers=fresh, json=body).json()["id"] == renewed.json()["id"]
    from uuid import UUID
    db.expire_all()
    assert db.get(NotificationConfirmation, UUID(old["id"])).credential_version == old_credential
    db.refresh(owner)
    new_confirmation = service.NotificationConfirmationView.model_validate(renewed.json())
    result = run_job(db, owner, new_confirmation)
    assert result.status == "succeeded"
    if first:
        assert result.id != first.id
        assert not service.list_drafts(db, owner, shipment.id)[0].is_current
    assert service.request_draft(db, owner, new_confirmation.id, uuid4(), False).id == result.id
    assert run_job(db, owner, new_confirmation, regenerate=True).status == "succeeded"
    assert len(calls) == (3 if generated else 2)


def test_delivered_during_generation_makes_draft_historical(db, business_accounts):
    from app.domain.drafts import service

    owner = business_accounts[0][0]
    shipment = copy_case(db, owner, "delayed")
    tracking = advance_demo(db, owner, shipment.id, 97, uuid4())
    alert = next(a for a in tracking.alerts if a.closed_at is None)
    confirmation = service.confirm_notification(
        db, owner, alert.id, alert.version, tracking.tracking_version, "en"
    )
    first = service.request_draft(db, owner, confirmation.id, uuid4(), False)
    replay = service.request_draft(db, owner, confirmation.id, uuid4(), False)
    assert first.id == replay.id
    assert service.list_drafts(db, owner, shipment.id) == []
    advance_demo(db, owner, shipment.id, 240, uuid4())
    with pytest.raises(HTTPException) as error:
        service.request_draft(db, owner, confirmation.id, uuid4(), True)
    assert error.value.status_code == 409


@pytest.fixture
def confirmed(db, business_accounts):
    from app.domain.drafts import service

    owner = business_accounts[0][0]
    shipment = copy_case(db, owner, "delayed")
    tracking = advance_demo(db, owner, shipment.id, 97, uuid4())
    alert = next(a for a in tracking.alerts if a.closed_at is None)
    confirmation = service.confirm_notification(
        db, owner, alert.id, alert.version, tracking.tracking_version, "en"
    )
    return owner, shipment, tracking, alert, confirmation


def protocol(monkeypatch, callback=None, *, usage=True, content=None, status=200):
    import json

    import httpx

    from tests.integration.test_assistant import install

    calls = []

    def handler(request):
        calls.append(request)
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        facts = data["facts_untrusted"]
        if callback:
            callback(facts)
        output = {
            "language": data["language"],
            "text": data["draft_facts"].get("required_text") or (
                "Simulated tracking: the package may require attention."
                if data["language"] == "en" else "模拟轨迹：包裹可能需要关注。"
            ),
            "source_event_ids": [facts["alert"]["source_event_id"]],
            "simulated": True,
            "uncertainty": True,
        }
        if content:
            output.update(content)
        return httpx.Response(
            status,
            json={
                "id": "protocol-receipt",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(output)},
                    }
                ],
                **(
                    {"usage": {"prompt_tokens": 100, "completion_tokens": 20}}
                    if usage
                    else {}
                ),
            },
        )

    install(monkeypatch, handler)
    return calls


def test_bilingual_draft_requests_share_reference_reason_and_utc_times(db, confirmed, monkeypatch):
    import json

    from app.domain.drafts import service

    owner, shipment, tracking, alert, _ = confirmed
    calls = protocol(monkeypatch)
    for language in ("zh", "en"):
        confirmation = service.confirm_notification(
            db, owner, alert.id, alert.version, tracking.tracking_version, language
        )
        assert run_job(db, owner, confirmation).status == "succeeded"

    payloads = [json.loads(json.loads(call.content)["messages"][1]["content"]) for call in calls]
    shared_fields = ("package_reference", "source_event_time_utc", "as_of_utc", "alert_reason")
    chinese, english = (payload["draft_facts"] for payload in payloads)
    assert [payload["language"] for payload in payloads] == ["zh", "en"]
    assert {field: chinese[field] for field in shared_fields} == {
        field: english[field] for field in shared_fields
    }
    package = next(package for package in tracking.packages if package.package_id == alert.package_id)
    source = next(event for event in tracking.events if event.id == alert.source_event_id)
    assert chinese["package_reference"] == package.reference
    assert chinese["source_event_time_utc"] == source.event_time.strftime("%Y-%m-%d %H:%M UTC")
    assert chinese["as_of_utc"] == tracking.demo_now.strftime("%Y-%m-%d %H:%M UTC")
    assert chinese["alert_reason"] == alert.reason
    assert chinese["next_step"] == "下一步可能需要核对最新的模拟轨迹。"
    assert english["next_step"] == "As a next step, we may need to review the latest simulated tracking updates."
    for expected in (chinese, english):
        required = expected["required_text"]
        assert all(expected[field] in required for field in ("package_reference", "source_event_time_utc", "as_of_utc", "next_step"))
        assert "72" in required
    assert "原因未知" in chinese["required_text"] and "The reason is unknown." in english["required_text"]


def run_job(db, owner, confirmation, *, regenerate=False):
    from app.domain.budget.gateway import WorkerExtraction
    from app.domain.drafts import service
    from app.domain.jobs.models import Job
    from app.domain.jobs.schemas import JobView
    from app.domain.jobs.service import claim_job

    job = service.request_draft(db, owner, confirmation.id, uuid4(), regenerate)
    lease = claim_job(db, "draft-tests")
    # Fixtures leave no pending job from earlier tests after session user teardown.
    while lease is not None and lease.id != job.id:
        old = db.get(Job, lease.id)
        old.status = "failed"
        db.add(old)
        db.commit()
        lease = claim_job(db, "draft-tests")
    assert isinstance(lease, JobView)
    return service.generate_job(
        db, job.id, WorkerExtraction(worker_id=lease.worker_id, attempt=lease.attempt)
    )


@pytest.mark.parametrize("change", ["generate", "edit"])
def test_draft_change_invalidates_assistant_evidence(db, confirmed, monkeypatch, change):
    import json

    from app.domain.assistant import service as assistant
    from app.domain.drafts import service
    from tests.integration.test_assistant import install, reply

    owner, shipment, _, _, confirmation = confirmed
    protocol(monkeypatch)
    assert run_job(db, owner, confirmation).status == "succeeded"
    original = service.list_drafts(db, owner, shipment.id)[0]
    conversation = assistant.create_conversation(db, owner, shipment.id, uuid4())

    def read_drafts():
        calls = []
        def handler(request):
            calls.append(json.loads(request.content))
            if len(calls) == 1:
                return reply([("read-drafts", {})])
            from app.domain.assistant.models import AssistantTool
            tool = db.exec(select(AssistantTool).where(AssistantTool.turn_id ==
                assistant.read_conversation(db, owner, conversation.id).turns[-1].id)).first()
            return reply(content=json.dumps({"category": "business", "text": "已读取草稿",
                                             "citations": [str(tool.id)]}))
        install(monkeypatch, handler)
        return assistant.run_turn(db, owner, conversation.id, shipment.id, "读取草稿", uuid4())

    turn = read_drafts()
    assert turn.is_success and turn.is_current and turn.tools[0].is_current
    assert turn.tools[0].result["drafts"][0]["text"] == original.text
    before = assistant.sources(db, service.owned_shipment(db, owner, shipment.id))
    foreign = copy_case(db, owner, "delayed")
    foreign_before = assistant.sources(db, service.owned_shipment(db, owner, foreign.id))
    if change == "generate":
        protocol(monkeypatch)
        assert run_job(db, owner, confirmation, regenerate=True).status == "succeeded"
    else:
        service.edit_draft(db, owner, original.id, original.version, "Edited persisted draft")
    after = assistant.sources(db, service.owned_shipment(db, owner, shipment.id))
    assert assistant.sources(db, service.owned_shipment(db, owner, foreign.id)) == foreign_before
    assert before["drafts"] == [{"id": str(original.id), "version": original.version}]
    assert {k: v for k, v in before.items() if k != "drafts"} == {
        k: v for k, v in after.items() if k != "drafts"}
    history = assistant.read_conversation(db, owner, conversation.id).turns[0]
    assert not history.is_current
    assert not history.tools[0].is_current

    def followup(request):
        context = json.loads(json.loads(request.content)["messages"][1]["content"])
        assert context["history_untrusted"][0]["is_current"] is False
        return reply(content=json.dumps({"category": "clarification", "field": "change_target"}))
    install(monkeypatch, followup)
    assert assistant.run_turn(db, owner, conversation.id, shipment.id, "继续", uuid4()).is_success


@pytest.mark.parametrize("boundary", ["model", "tool"])
def test_draft_change_rechecked_during_assistant_turn(db, confirmed, monkeypatch, boundary):
    import json

    from app.domain.assistant import service as assistant
    from app.domain.assistant import tools
    from app.domain.drafts import service
    from tests.integration.test_assistant import install, reply

    owner, shipment, _, _, confirmation = confirmed
    protocol(monkeypatch)
    assert run_job(db, owner, confirmation).status == "succeeded"
    original = service.list_drafts(db, owner, shipment.id)[0]
    conversation = assistant.create_conversation(db, owner, shipment.id, uuid4())
    def edit():
        service.edit_draft(db, owner, original.id, original.version, "Changed during dispatch")
    execute = tools.execute
    def changed_tool(*args):
        result = execute(*args)
        edit()
        return result
    if boundary == "tool":
        monkeypatch.setattr(tools, "execute", changed_tool)
    def handler(_request):
        if boundary == "model":
            edit()
            return reply(content=json.dumps({"category": "clarification", "field": "change_target"}))
        return reply([("read-drafts", {})])
    install(monkeypatch, handler)
    turn = assistant.run_turn(db, owner, conversation.id, shipment.id, "读取草稿", uuid4())
    assert turn.status == "failed" and turn.error_category == "source_changed"
    assert not turn.is_current
    assert all(not tool.is_current for tool in turn.tools)


def test_paid_result_during_delivery_is_history(db, confirmed, monkeypatch):
    from app.domain.drafts import service

    owner, shipment, _, _, confirmation = confirmed
    owner_id, credential = owner.id, owner.credential_version

    def deliver(facts):
        from app.models import User

        assert all(e["code"] == "dispatched" for e in facts["events"])
        with Session(engine) as other:
            advance_demo(
                other,
                User(id=owner_id, credential_version=credential),
                shipment.id,
                240,
                uuid4(),
            )

    calls = protocol(monkeypatch, deliver)
    result = run_job(db, owner, confirmation)
    assert len(calls) == 1
    assert result.error_category == "source_changed"
    drafts = service.list_drafts(db, owner, shipment.id)
    assert len(drafts) == 1 and drafts[0].is_current is False
    replay = service.request_draft(db, owner, confirmation.id, uuid4(), False)
    assert replay.id == result.id and len(calls) == 1


def test_success_replay_edit_regenerate_language_and_usage(db, confirmed, monkeypatch):
    from app.domain.assistant import tools
    from app.domain.budget.models import UsageReservation
    from app.domain.drafts import service

    owner, shipment, tracking, alert, confirmation = confirmed
    calls = protocol(monkeypatch)
    assert service.list_drafts(db, owner, shipment.id) == [] and not calls
    first = run_job(db, owner, confirmation)
    assert first.status == "succeeded"
    draft = service.list_drafts(db, owner, shipment.id)[0]
    saved = service.edit_draft(db, owner, draft.id, 1, "User edited text")
    assert saved.version == 2 and saved.origin == "user"
    assert service.list_drafts(db, owner, shipment.id)[0].text == draft.text
    with pytest.raises(HTTPException) as error:
        service.edit_draft(db, owner, draft.id, 1, "stale edit")
    assert error.value.status_code == 409
    assert (
        service.request_draft(db, owner, confirmation.id, uuid4(), False).id == first.id
    )
    second = run_job(db, owner, confirmation, regenerate=True)
    assert second.id != first.id and len(calls) == 2
    assert (
        len(
            db.exec(
                select(UsageReservation).where(UsageReservation.owner_id == owner.id)
            ).all()
        )
        == 2
    )
    zh = service.confirm_notification(
        db, owner, alert.id, alert.version, tracking.tracking_version, "zh"
    )
    assert zh.id != confirmation.id and len(calls) == 2
    assert run_job(db, owner, zh).status == "succeeded" and len(calls) == 3
    assert service.request_draft(db, owner, zh.id, uuid4(), False).status == "succeeded"
    result = tools.execute(db, owner, shipment.id, "read-drafts", tools.Empty())
    assert result["available"] and len(result["drafts"]) == 4 and len(calls) == 3


@pytest.mark.parametrize(
    "usage,content,status,expected",
    [
        (False, None, 200, "usage_unknown"),
        (True, {"source_event_ids": [str(uuid4())]}, 200, "invalid_output"),
        (True, {"text": "We contacted the carrier. Simulated."}, 200, "invalid_output"),
        (True, {"text": "Simulated update: the no-update alert may be due to a system error."}, 200, "invalid_output"),
        (True, {"uncertainty": False}, 200, "invalid_output"),
        (True, {"language": "zh"}, 200, "invalid_output"),
        (True, None, 401, "model_credentials"),
        (True, None, 503, "model_unavailable"),
    ],
)
def test_failure_never_fake_draft_or_automatic_retry(
    db, confirmed, monkeypatch, usage, content, status, expected
):
    from app.domain.budget.models import UsageReservation
    from app.domain.drafts import service
    from app.domain.jobs.service import retry_job

    owner, shipment, _, _, confirmation = confirmed
    calls = protocol(monkeypatch, usage=usage, content=content, status=status)
    result = run_job(db, owner, confirmation)
    assert result.error_category == expected and result.status == "failed"
    assert service.list_drafts(db, owner, shipment.id) == []
    assert (
        service.request_draft(db, owner, confirmation.id, uuid4(), False).id
        == result.id
    )
    with pytest.raises(HTTPException) as error:
        retry_job(db, owner, result.id)
    assert error.value.status_code == 409 and len(calls) == 1
    reservation = db.exec(
        select(UsageReservation).where(UsageReservation.owner_id == owner.id)
    ).one()
    assert reservation.status == ("settled" if usage else "uncertain")


def test_owner_admin_api_and_unconfigured_zero_calls(
    client, db, confirmed, business_accounts, monkeypatch
):
    from app.core.config import settings
    from app.domain.drafts import service

    owner, shipment, tracking, alert, confirmation = confirmed
    calls = protocol(monkeypatch)
    monkeypatch.setattr(settings, "MODEL_CALLS_AUTHORIZED", False)
    result = run_job(db, owner, confirmation)
    assert result.error_category == "model_unavailable" and not calls
    body = {
        "alert_version": alert.version,
        "tracking_version": tracking.tracking_version,
        "language": "en",
    }
    for _, headers in business_accounts[1:]:
        assert (
            client.post(
                f"/api/v1/drafts/alerts/{alert.id}/confirm", headers=headers, json=body
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/drafts/shipments/{shipment.id}", headers=headers
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/drafts/confirmations/{confirmation.id}/generate",
                headers=headers,
                json={"request_id": str(uuid4())},
            ).status_code
            == 404
        )
    assert service.list_drafts(db, owner, shipment.id) == []


def test_concurrent_requests_and_execution_use_one_http_call(
    db, confirmed, monkeypatch
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from app.domain.budget.gateway import WorkerExtraction
    from app.domain.drafts import service
    from app.domain.jobs.service import claim_job
    from app.models import User

    owner, _, _, _, confirmation = confirmed
    owner_id, credential = owner.id, owner.credential_version
    db.commit()

    def enqueue(_):
        with Session(engine) as other:
            return service.request_draft(
                other,
                User(id=owner_id, credential_version=credential),
                confirmation.id,
                uuid4(),
                False,
            )

    with ThreadPoolExecutor(2) as pool:
        jobs = list(pool.map(enqueue, range(2)))
    assert jobs[0].id == jobs[1].id
    lease = claim_job(db, "concurrent-draft")
    while lease and lease.id != jobs[0].id:
        from app.domain.jobs.models import Job

        old = db.get(Job, lease.id)
        old.status = "failed"
        db.add(old)
        db.commit()
        lease = claim_job(db, "concurrent-draft")
    entered, release = Event(), Event()
    calls = protocol(monkeypatch, lambda facts: (entered.set(), release.wait(10)))
    request = WorkerExtraction(worker_id=lease.worker_id, attempt=lease.attempt)

    def execute():
        with Session(engine) as other:
            return service.generate_job(other, lease.id, request)

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(execute)
        assert entered.wait(10)
        second = pool.submit(execute)
        assert second.result(timeout=10).status == "running"
        release.set()
        assert first.result(timeout=10).status == "succeeded"
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["active", "credential", "source"])
def test_revoked_after_budget_before_network_is_zero_calls(
    db, confirmed, monkeypatch, change
):
    from app.domain.budget import service as budget
    from app.domain.budget.models import UsageReservation
    from app.models import User

    owner, shipment, _, _, confirmation = confirmed
    owner_id = owner.id
    calls = protocol(monkeypatch)
    reserve = budget.reserve_usage

    def revoke(*args, **kwargs):
        result = reserve(*args, **kwargs)
        with Session(engine) as other:
            user = other.get(User, owner_id)
            if change == "active":
                user.is_active = False
            elif change == "credential":
                user.credential_version += 1
            else:
                from app.domain.tracking.models import TrackingClock

                clock = other.get(TrackingClock, shipment.id)
                clock.tracking_version += 1
                other.add(clock)
            other.add(user)
            other.commit()
        return result

    monkeypatch.setattr(budget, "reserve_usage", revoke)
    result = run_job(db, owner, confirmation)
    assert result.status == "failed" and result.error_category == (
        "source_changed" if change == "source" else "owner_inactive"
    )
    assert not calls
    reservation = db.exec(
        select(UsageReservation).where(UsageReservation.owner_id == owner_id)
    ).one()
    assert reservation.reconciliation_evidence == "not_dispatched"


@pytest.mark.parametrize("change", ["active", "credential"])
def test_revoke_during_network_keeps_paid_history(db, confirmed, monkeypatch, change):
    from app.domain.drafts.models import NotificationDraft
    from app.models import User

    owner, _, _, _, confirmation = confirmed
    owner_id = owner.id

    def revoke(_facts):
        with Session(engine) as other:
            user = other.get(User, owner_id, with_for_update=True)
            if change == "active":
                user.is_active = False
            else:
                user.credential_version += 1
            other.add(user)
            other.commit()

    calls = protocol(monkeypatch, revoke)
    result = run_job(db, owner, confirmation)
    assert len(calls) == 1 and result.error_category == "owner_inactive"
    assert (
        db.exec(select(NotificationDraft).where(NotificationDraft.job_id == result.id))
        .one()
        .origin
        == "model"
    )


def test_budget_and_prestart_source_change(db, confirmed, monkeypatch):
    from decimal import Decimal

    from app.domain.budget import service as budget
    from app.domain.budget.gateway import WorkerExtraction
    from app.domain.budget.models import BudgetMonth
    from app.domain.drafts import service
    from app.domain.jobs.models import Job

    owner, shipment, _, _, confirmation = confirmed
    calls = protocol(monkeypatch)
    month = db.get(BudgetMonth, budget.current_month())
    if month is None:
        month = BudgetMonth(month=budget.current_month())
    month.spent_estimate = Decimal("40")
    db.add(month)
    db.commit()
    result = run_job(db, owner, confirmation)
    assert result.error_category == "budget_paused" and not calls
    month = db.get(BudgetMonth, budget.current_month())
    month.spent_estimate = Decimal("0")
    db.add(month)
    db.commit()
    next_job = service.request_draft(db, owner, confirmation.id, uuid4(), True)
    job = db.get(Job, next_job.id)
    from datetime import UTC, datetime

    job.status, job.worker_id, job.attempt, job.heartbeat = (
        "running",
        "stale",
        1,
        datetime.now(UTC),
    )
    db.add(job)
    db.commit()
    advance_demo(db, owner, shipment.id, 1, uuid4())
    result = service.generate_job(
        db, job.id, WorkerExtraction(worker_id="stale", attempt=1)
    )
    assert result.error_category == "source_changed" and not calls


def test_internal_api_requires_token_and_exact_lease(
    client, db, confirmed, monkeypatch
):
    from app.core.config import settings
    from app.domain.drafts import service

    owner, _, _, _, confirmation = confirmed
    calls = protocol(monkeypatch)
    monkeypatch.setattr(settings, "WORKER_API_TOKEN", "protocol-internal")
    job = service.request_draft(db, owner, confirmation.id, uuid4(), False)
    path = f"/api/v1/jobs/{job.id}/draft"
    body = {"worker_id": "forged", "attempt": 1}
    assert client.post(path, json=body).status_code == 401
    response = client.post(
        path, json=body, headers={"X-Worker-Token": "protocol-internal"}
    )
    assert response.status_code == 409
    assert not calls


@pytest.mark.parametrize("workspace", [None, "ws-vojr9kcccllpqein"])
def test_qwen_draft_uses_reserved_endpoint(db, confirmed, monkeypatch, workspace):
    from sqlmodel import select

    from app.core.config import settings
    from app.domain.budget.models import UsageReservation

    owner, shipment, tracking, alert, confirmation = confirmed
    calls = protocol(monkeypatch)
    monkeypatch.setattr(settings, "MODEL_PROVIDER", "qwen")
    monkeypatch.setattr(settings, "BAILIAN_WORKSPACE_ID", workspace)
    monkeypatch.setattr(settings, "DASHSCOPE_API_KEY", "offline-only")
    monkeypatch.setattr(settings, "MODEL_PRICE_SOURCE", "https://help.aliyun.com/prices")
    result = run_job(db, owner, confirmation)
    assert result.status == "succeeded"
    endpoint = (f"https://{workspace}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
                if workspace else "https://dashscope.aliyuncs.com/compatible-mode/v1")
    assert [str(req.url) for req in calls] == [endpoint + "/chat/completions"]
    rows = db.exec(select(UsageReservation).where(UsageReservation.owner_id == owner.id)).all()
    assert len(rows) == 1
    assert rows[0].endpoint == endpoint

@pytest.mark.parametrize(("rule", "kind", "reason", "english", "chinese"), [
    ("delivery_failed", "reported", "承运商模拟事件报告派送失败", "delivery failure", "派送失败"),
    ("delay", "suspected", "发运超过当前所选渠道上限5天，疑似延误，未承诺到达时间", "5-day limit", "5 天时效上限"),
])
def test_bilingual_draft_requires_complete_verified_event(rule, kind, reason, english, chinese):
    import json

    from app.domain.drafts.prompts import draft_facts_for, validate_output

    source_id, package_id = str(uuid4()), str(uuid4())
    facts = {
        "alert": {"rule": rule, "kind": kind, "reason": reason,
                  "source_event_id": source_id, "package_id": package_id},
        "events": [{"id": source_id, "event_time": "2026-01-01T00:00:00+00:00"}],
        "packages": [{"package_id": package_id, "reference": "SYNTHETIC-BOX"}],
        "demo_now": "2026-01-07T01:00:00+00:00",
    }
    for language, meaning in (("en", english), ("zh", chinese)):
        brief = draft_facts_for(facts, language)
        text = brief["required_text"]
        assert meaning in text
        assert all(brief[key] in text for key in ("package_reference", "source_event_time_utc", "as_of_utc", "next_step"))
        payload = {"language": language, "source_event_ids": [source_id],
                   "simulated": True, "uncertainty": kind == "suspected", "text": text}
        assert validate_output(json.dumps(payload), facts, language).text == text
        payload["text"] = text.replace(brief["package_reference"], "unknown")
        with pytest.raises(ValueError, match="verified facts"):
            validate_output(json.dumps(payload), facts, language)

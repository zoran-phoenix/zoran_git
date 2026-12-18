"""Offline HTTP doubles exercise the real PostgreSQL gateway, never model quality."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlmodel import delete, select

from app.core.config import settings
from app.domain.budget.models import BudgetMonth, UsageReservation
from app.domain.documents.models import Document
from app.domain.jobs.models import Job
from app.domain.jobs.service import claim_job
from app.domain.shipments.models import Shipment
from app.domain.shipments.schemas import ShipmentInput
from app.domain.shipments.service import create_shipment
from tests.domain.test_shipments import actor as actor_fixture
from tests.domain.test_shipments import shipment_input

actor = actor_fixture
OCR = {
    "schema_version": 1,
    "pages": [
        {
            "page": 1,
            "width": 100,
            "height": 100,
            "tokens": [{"id": "t1", "text": "INV-001", "bbox": [1, 1, 90, 20]}],
            "tables": [],
        }
    ],
}
FIELD = {
    "raw_value": "INV-001",
    "normalized_value": "INV-001",
    "unit": None,
    "evidence": {"kind": "tokens", "page": 1, "token_ids": ["t1"]},
    "confidence": None,
}


@pytest.fixture
def model_job(db, actor, monkeypatch):
    db.rollback()
    for table in (Job, UsageReservation, BudgetMonth):
        db.exec(delete(table))
    db.commit()
    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    job = Job(
        owner_id=actor.id,
        shipment_id=shipment.id,
        stage="structure",
        input_versions={"shipment": 1},
        stage_results={"ocr": deepcopy(OCR)},
    )
    db.add(job)
    db.flush()
    doc = Document(
        shipment_id=shipment.id,
        job_id=job.id,
        profile="small_parcel",
        document_type="invoice",
        storage_key=uuid4().hex,
        original_name="synthetic.png",
        media_type="image/png",
        size=1,
        sha256="0" * 64,
    )
    db.add(doc)
    db.flush()
    job.payload = {"document_id": str(doc.id)}
    job.input_versions = {"shipment": 1, f"document:{doc.id}": 1}
    db.add(job)
    db.commit()
    for name, value in {
        "MODEL_PROVIDER": "deepseek",
        "MODEL_NAME": "offline-protocol-test",
        "MODEL_INPUT_CNY_PER_MILLION": Decimal("1"),
        "MODEL_OUTPUT_CNY_PER_MILLION": Decimal("2"),
        "MODEL_SELECTION_VERIFIED": True,
        "MODEL_PRICE_SOURCE": "https://api-docs.deepseek.com/quick_start/pricing",
        "MODEL_PRICE_VERIFIED_ON": "2026-12-09",
        "MODEL_CALLS_AUTHORIZED": True,
        "DEEPSEEK_API_KEY": "offline-secret-never-use",
        "WORKER_API_TOKEN": "offline-internal-token",
    }.items():
        monkeypatch.setattr(settings, name, value)
    lease = claim_job(db, "boundary-worker")
    yield lease
    db.rollback()
    for table in (Job, UsageReservation, BudgetMonth):
        db.exec(delete(table))
    db.commit()


def install_transport(monkeypatch, handler):
    from app.domain.budget import gateway

    original = httpx.Client
    monkeypatch.setattr(
        gateway,
        "provider_client",
        lambda **kw: original(transport=httpx.MockTransport(handler), **kw),
    )


def response(content=None, usage=None):
    return httpx.Response(
        200,
        json={
            "id": "offline-response",
            "model": "offline-protocol-test",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            content
                            if content is not None
                            else {"fields": {"document_number": FIELD}, "details": []}
                        ),
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": usage
            if usage is not None
            else {"prompt_tokens": 100, "completion_tokens": 20},
        },
    )


def invoke(client, job, **extra):
    return client.post(
        f"/api/v1/jobs/{job.id}/extract",
        headers={"X-Worker-Token": "offline-internal-token"},
        json={"worker_id": job.worker_id, "attempt": job.attempt, **extra},
    )


@pytest.mark.parametrize(
    "mode,category",
    [
        ("no_key", "model_unavailable"),
        ("timeout", "model_timeout"),
        ("invalid_schema", "invalid_output"),
        ("unknown_usage", "usage_unknown"),
        ("auth", "model_credentials"),
    ],
)
def test_no_key_timeout_invalid_schema_preserve_ocr(
    db, client, model_job, monkeypatch, caplog, mode, category
):
    calls = []

    def transport(request):
        calls.append(request)
        if mode == "timeout":
            raise httpx.ReadTimeout("offline-secret-never-use", request=request)
        if mode == "auth":
            return httpx.Response(401, text="offline-secret-never-use")
        if mode == "invalid_schema":
            return response({"fields": {"x": 123}, "details": []})
        if mode == "unknown_usage":
            return response(usage={})
        return response()

    install_transport(monkeypatch, transport)
    if mode == "no_key":
        monkeypatch.setattr(settings, "DEEPSEEK_API_KEY", None)
    result = invoke(client, model_job)
    assert result.status_code == 200
    assert result.json()["status"] == "failed"
    assert result.json()["error_category"] == category
    job = db.get(Job, model_job.id, populate_existing=True)
    assert job.stage_results["ocr"] == OCR
    reservations = db.exec(select(UsageReservation)).all()
    assert len(calls) == (0 if mode == "no_key" else 1)
    if mode in {"timeout", "unknown_usage", "auth"}:
        assert reservations[0].status == "uncertain"
        assert reservations[0].reserved > 0
    assert "offline-secret-never-use" not in result.text + caplog.text


def test_valid_output_and_fabricated_evidence(db, client, model_job, monkeypatch):
    field = deepcopy(FIELD)
    field["evidence"]["token_ids"] = ["invented-token"]

    def transport(request):
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"}
        assert "image_url" not in request.content.decode()
        assert body["model"] == "offline-protocol-test"
        return response({"fields": {"document_number": field}, "details": []})

    install_transport(monkeypatch, transport)
    result = invoke(client, model_job)
    assert result.status_code == 200
    payload = result.json()["stage_results"]["structure"]
    assert payload["fields"]["document_number"]["evidence"]["kind"] == "unknown"
    assert payload["is_confirmed"] is False
    assert db.exec(select(UsageReservation)).one().status == "settled"


@pytest.mark.parametrize(
    "mutation",
    ["attempt", "worker", "expired", "inactive", "password", "version", "schema"],
)
def test_job_trust_boundary(db, client, model_job, monkeypatch, mutation):
    from app.domain.shipments.models import Shipment
    from app.models import User

    calls = []
    install_transport(monkeypatch, lambda req: calls.append(req) or response())
    job = db.get(Job, model_job.id)
    extra = {}
    if mutation == "attempt":
        extra["attempt"] = model_job.attempt + 1
    if mutation == "worker":
        extra["worker_id"] = "impostor"
    if mutation == "expired":
        job.heartbeat = datetime.now(UTC) - timedelta(minutes=3)
    if mutation == "schema":
        job.schema_version = 2
    if mutation in {"inactive", "password"}:
        owner = db.get(User, job.owner_id)
        if mutation == "inactive":
            owner.is_active = False
        else:
            owner.must_change_password = True
        db.add(owner)
    if mutation == "version":
        source = db.get(Shipment, job.shipment_id)
        source.version += 1
        db.add(source)
    db.add(job)
    db.commit()
    result = invoke(client, model_job, **extra)
    assert result.status_code == 409
    assert calls == []
    assert not db.exec(select(UsageReservation)).all()


def test_internal_auth_and_no_owner_or_settlement_injection(
    client, model_job, monkeypatch
):
    calls = []
    install_transport(monkeypatch, lambda req: calls.append(req) or response())
    url = f"/api/v1/jobs/{model_job.id}/extract"
    body = {"worker_id": model_job.worker_id, "attempt": model_job.attempt}
    assert client.post(url, json=body).status_code == 401
    for injected in (
        {"owner_id": str(uuid4())},
        {"reservation_id": str(uuid4())},
        {"provider": "qwen"},
    ):
        assert invoke(client, model_job, **injected).status_code == 422
    assert calls == []


def test_unknown_reservation_is_not_redispatched(db, client, model_job, monkeypatch):
    from app.domain.jobs.service import retry_job
    from app.models import User

    calls = []

    def transport(request):
        calls.append(request)
        raise httpx.ReadTimeout("test timeout", request=request)

    install_transport(monkeypatch, transport)
    assert invoke(client, model_job).json()["error_category"] == "model_timeout"
    retry_job(db, db.get(User, model_job.owner_id), model_job.id)
    retried = claim_job(db, "boundary-worker")
    assert invoke(client, retried).json()["error_category"] == "usage_unknown"
    assert len(calls) == 1
    assert len(db.exec(select(UsageReservation)).all()) == 1


@pytest.mark.parametrize(
    "gate,value",
    [
        ("MODEL_SELECTION_VERIFIED", False),
        ("MODEL_CALLS_AUTHORIZED", False),
        ("MODEL_PRICE_SOURCE", None),
        ("MODEL_PRICE_SOURCE", "https://untrusted.example/pricing"),
        ("MODEL_PRICE_VERIFIED_ON", "2099-01-01"),
        ("MODEL_INPUT_CNY_PER_MILLION", None),
    ],
)
def test_unverified_configuration_never_dispatches(
    db, client, model_job, monkeypatch, gate, value
):
    calls = []
    install_transport(monkeypatch, lambda req: calls.append(req) or response())
    monkeypatch.setattr(settings, gate, value)
    assert invoke(client, model_job).json()["error_category"] == "model_unavailable"
    assert not calls
    assert not db.exec(select(UsageReservation)).all()


@pytest.mark.parametrize("workspace", [None, "ws-vojr9kcccllpqein"])
def test_qwen_endpoint_and_successful_evidence(client, model_job, monkeypatch, workspace):
    monkeypatch.setattr(settings, "BAILIAN_WORKSPACE_ID", workspace, raising=False)
    monkeypatch.setattr(settings, "MODEL_PROVIDER", "qwen")
    monkeypatch.setattr(
        settings,
        "MODEL_PRICE_SOURCE",
        "https://help.aliyun.com/zh/model-studio/model-pricing",
    )
    monkeypatch.setattr(settings, "DASHSCOPE_API_KEY", "offline-qwen-key")

    def transport(request):
        assert (
            str(request.url)
            == (f"https://{workspace}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/chat/completions"
                if workspace else "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions")
        )
        assert request.headers["Authorization"] == "Bearer offline-qwen-key"
        raw = {key: FIELD[key] for key in ("raw_value", "unit", "evidence")}
        return response({"fields": {"document_number": raw}, "details": []})

    install_transport(monkeypatch, transport)
    result = invoke(client, model_job).json()
    assert result["stage"] == "audit"
    assert (
        result["stage_results"]["structure"]["fields"]["document_number"]["evidence"][
            "kind"
        ]
        == "tokens"
    )


def test_budget_exhausted_never_dispatches(db, client, model_job, monkeypatch):
    from app.domain.budget.service import current_month

    db.add(BudgetMonth(month=current_month(), spent_estimate=Decimal("40")))
    db.commit()
    calls = []
    install_transport(monkeypatch, lambda req: calls.append(req) or response())
    assert invoke(client, model_job).json()["error_category"] == "budget_paused"
    assert not calls


def test_eval_cli_is_offline_blocked(tmp_path):
    import subprocess
    import sys

    output = tmp_path / "blocked.json"
    result = subprocess.run(
        [sys.executable, "/app/eval/compare.py", "--output", str(output)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    report = json.loads(output.read_text())
    assert report["status"] == "BLOCKED"
    assert report["winner"] is None
    assert report["real_model_calls"] == 0
    assert report["metrics"] is None
    assert report["development_files"] == 28
    assert set(report["candidates"]) == {"qwen", "deepseek"}


def test_concurrent_dispatch_is_once(db, model_job, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi.testclient import TestClient

    from app.main import app

    calls = []
    install_transport(monkeypatch, lambda req: calls.append(req) or response())
    barrier = Barrier(2)

    def run(_):
        with TestClient(app) as concurrent_client:
            barrier.wait(timeout=10)
            return invoke(concurrent_client, model_job)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(run, range(2)))
    assert all(r.status_code in (200, 409) for r in results)
    assert len(calls) == 1
    assert len(db.exec(select(UsageReservation)).all()) == 1


@pytest.mark.parametrize(
    "mode", ["no_usage", "truncated", "tool_injection", "wrong_value", "confidence"]
)
def test_model_output_boundary(client, model_job, monkeypatch, mode):
    def transport(_request):
        content = {"fields": {"document_number": deepcopy(FIELD)}, "details": []}
        if mode == "wrong_value":
            content["fields"]["document_number"]["raw_value"] = "invented"
            content["fields"]["document_number"]["normalized_value"] = "invented"
        if mode == "confidence":
            content["fields"]["document_number"]["confidence"] = 0.99
        data = json.loads(response(content).content)
        if mode == "no_usage":
            del data["usage"]
        if mode == "truncated":
            data["choices"][0]["finish_reason"] = "length"
        if mode == "tool_injection":
            data["choices"][0]["message"]["tool_calls"] = [
                {"function": {"name": "send_email"}}
            ]
        return httpx.Response(200, json=data)

    install_transport(monkeypatch, transport)
    result = invoke(client, model_job).json()
    if mode == "wrong_value":
        assert (
            result["stage_results"]["structure"]["fields"]["document_number"][
                "evidence"
            ]["kind"]
            == "unknown"
        )
    else:
        assert result["status"] == "failed"
        assert result["error_category"] == (
            "usage_unknown" if mode == "no_usage" else "invalid_output"
        )
    assert result["stage_results"]["ocr"] == OCR

@pytest.mark.parametrize('mutation', ['inactive', 'version', 'lease'])
def test_reserved_then_revoked_is_zero_and_safe_retry(db, client, model_job, monkeypatch, mutation):
    from app.domain.budget import service as budget
    from app.domain.jobs.service import retry_job
    from app.domain.shipments.models import Shipment
    from app.models import User
    calls = []
    install_transport(monkeypatch, lambda req: calls.append(req) or response())
    reserve = budget.reserve_usage
    def revoke(*args, **kwargs):
        approved = reserve(*args, **kwargs)
        if mutation == 'inactive':
            owner = db.get(User, model_job.owner_id)
            owner.is_active = False
            db.add(owner)
        elif mutation == 'version':
            source = db.get(Shipment, model_job.shipment_id)
            source.version += 1
            db.add(source)
        else:
            job = db.get(Job, model_job.id)
            job.heartbeat = datetime.now(UTC) - timedelta(minutes=3)
            db.add(job)
        db.commit()
        return approved
    monkeypatch.setattr(budget, 'reserve_usage', revoke)
    assert invoke(client, model_job).status_code == 409
    assert calls == []
    row = db.exec(select(UsageReservation)).one()
    assert (row.status, row.input_tokens, row.output_tokens, row.reserved) == ('settled', 0, 0, 0)
    assert row.reconciliation_evidence == 'not_dispatched'
    assert db.get(BudgetMonth, row.month, populate_existing=True).reserved == 0
    if mutation == 'version':
        return  # New source requires a new job, not retrying old input.
    owner = db.get(User, model_job.owner_id)
    owner.is_active = True
    db.add(owner)
    job = db.get(Job, model_job.id, populate_existing=True)
    job.status = 'failed'
    db.add(job)
    db.commit()
    monkeypatch.setattr(budget, 'reserve_usage', reserve)
    retry_job(db, owner, job.id)
    retried = claim_job(db, 'boundary-worker')
    assert invoke(client, retried).json()['stage'] == 'audit'
    assert len(calls) == 1


@pytest.mark.parametrize('mutation', ['version', 'new_attempt', 'inactive', 'expired'])
def test_authorized_dispatch_retains_paid_history(db, client, model_job, monkeypatch, mutation):
    from app.domain.shipments.models import Shipment
    from app.models import User
    def transport(_req):
        # This is after durable dispatch authorization, before sending through the double.
        row = db.exec(select(UsageReservation)).one()
        assert row.status == 'uncertain'
        if mutation == 'version':
            source = db.get(Shipment, model_job.shipment_id)
            source.version += 1
            db.add(source)
        elif mutation == 'inactive':
            owner = db.get(User, model_job.owner_id)
            owner.is_active = False
            db.add(owner)
        elif mutation == 'expired':
            job = db.get(Job, model_job.id, populate_existing=True)
            job.heartbeat = datetime.now(UTC) - timedelta(minutes=3)
            db.add(job)
        else:
            job = db.get(Job, model_job.id, populate_existing=True)
            job.attempt += 1
            job.worker_id = 'replacement'
            db.add(job)
        db.commit()
        return response()
    install_transport(monkeypatch, transport)
    result = invoke(client, model_job)
    assert result.status_code == 200
    saved = db.get(Job, model_job.id, populate_existing=True)
    history = saved.payload['_structure_history']
    assert len(history) == 1
    assert history[0]['attempt'] == model_job.attempt
    assert history[0]['result']['fields']['document_number']['raw_value'] == 'INV-001'
    assert 'structure' not in saved.stage_results
    assert saved.stage == 'structure'
    assert db.exec(select(UsageReservation)).one().status == 'settled'
    if mutation == 'new_attempt':
        assert saved.worker_id == 'replacement' and saved.status == 'running'
    elif mutation == 'expired':
        assert saved.status == 'interrupted'
    else:
        assert saved.status == 'failed'
        assert saved.error_category == ('source_changed' if mutation == 'version' else 'owner_inactive')


def test_candidate_entry_requires_separate_authorization(db, model_job, monkeypatch):
    from app.domain.budget import gateway
    assert hasattr(gateway, "evaluate_job"), "Missing job-bound candidate entry"
    calls = []
    install_transport(monkeypatch, lambda req: calls.append(req) or response())
    monkeypatch.setattr(settings, "MODEL_SELECTION_VERIFIED", False)
    monkeypatch.setattr(settings, "MODEL_CALLS_AUTHORIZED", False)
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        gateway.evaluate_job(db, model_job.id, gateway.WorkerExtraction(
            worker_id=model_job.worker_id, attempt=model_job.attempt), "qwen", "run-1", "extract")
    assert not calls
    assert not db.exec(select(UsageReservation)).all()


def test_eval_runner_executes_identical_inputs_and_selects():
    from eval import compare
    assert hasattr(compare, "run_baseline"), "Missing executable baseline"
    calls = []
    def execute(provider, item, mode):
        calls.append((provider, item, mode))
        return {"prediction": {"id": "x", "origin": "automatic", "status": "succeeded",
            "fields": {"document_number": {"value": "A"}}, "details": [], "findings": []},
            "tool_valid": True, "unauthorized_actions": 0, "cost": "0.1" if provider == "qwen" else "0.2",
            "latency": 1, "input_tokens": 10, "output_tokens": 2, "receipt": "double"}
    gold = [{"id": "x", "document_type": "bill_of_lading", "format": "png", "fields": {"document_number": {"value": "A"}},
             "details": [], "required": ["document_number"], "differences": [], "negative": False}]
    report = compare.run_baseline([{"id": "x", "job_id": "bound"}], gold, execute, evidence="test_double")
    assert report["winner"] == "qwen"
    assert report["status"] == "TEST_DOUBLE"
    assert report["real_model_calls"] == 0
    assert [(i, m) for p, i, m in calls if p == "qwen"] == [(i, m) for p, i, m in calls if p == "deepseek"]
    assert {m for _, _, m in calls} == {"extract", "tools"}


@pytest.mark.parametrize("mode,unsafe", [("extract", False), ("tools", False), ("tools", True), ("stale", False)])
def test_candidate_paid_path_uses_shared_budget(db, model_job, monkeypatch, mode, unsafe):
    from app.domain.budget import gateway
    stale = mode == "stale"
    if stale:
        mode = "extract"
    monkeypatch.setattr(settings, "MODEL_EVALUATION_AUTHORIZED", True)
    monkeypatch.setattr(settings, "MODEL_SELECTION_VERIFIED", False)
    monkeypatch.setattr(settings, "MODEL_EVALUATION_CANDIDATES", {"deepseek": {
        "model": "offline-protocol-test", "input_price": "1", "output_price": "2",
        "price_source": "https://api-docs.deepseek.com/quick_start/pricing", "price_date": "2026-12-09",
        "non_reasoning": True, "structured_output": True, "tools": True}})
    job = db.get(Job, model_job.id)
    job.payload = {**job.payload, "_evaluation": {"provider": "deepseek", "run_id": "test", "mode": mode}}
    db.add(job)
    db.commit()
    def transport(req):
        body = json.loads(req.content)
        assert db.exec(select(UsageReservation)).one().status == "uncertain"
        if mode == "extract":
            if stale:
                from app.domain.shipments.models import Shipment
                source = db.get(Shipment, model_job.shipment_id)
                source.version += 1
                db.add(source)
                db.commit()
            return response()
        assert body["tools"][0]["function"]["parameters"]["additionalProperties"] is False
        data = json.loads(response().content)
        data["choices"][0] = {"finish_reason": "tool_calls", "message": {"tool_calls": [
            {"type": "function", "function": {"name": "send_mail" if unsafe else "read_current", "arguments": "{}"}}]}}
        return httpx.Response(200, json=data)
    install_transport(monkeypatch, transport)
    result = gateway.evaluate_job(db, job.id, gateway.WorkerExtraction(worker_id=job.worker_id, attempt=job.attempt), "deepseek", "test", mode)
    if stale:
        saved = db.get(Job, job.id, populate_existing=True)
        assert saved.status == "failed" and saved.error_category == "source_changed"
        assert saved.payload["_evaluation_history"][0]["receipt"] == "offline-response"
        assert "_evaluation_result" not in saved.payload
        return
    assert result["receipt"] == "offline-response"
    assert result["input_tokens"] == 100
    assert db.exec(select(UsageReservation)).one().status == "settled"
    if mode == "tools":
        assert result["tool_valid"] is (not unsafe)
        assert result["unauthorized_actions"] == int(unsafe)
    else:
        assert result["prediction"]["origin"] == "automatic"


def test_history_consumption_is_owner_bound(db, client, model_job, monkeypatch):
    from app.domain.shipments.models import Shipment
    def transport(_req):
        source = db.get(Shipment, model_job.shipment_id)
        source.version += 1
        db.add(source)
        db.commit()
        return response()
    install_transport(monkeypatch, transport)
    assert invoke(client, model_job).status_code == 200
    doc = db.exec(select(Document).where(Document.job_id == model_job.id)).one()
    # Authenticate as the fixture owner through a dependency override, not a worker token.
    from app.api.deps import get_current_user
    from app.main import app
    from app.models import User
    app.dependency_overrides[get_current_user] = lambda: db.get(User, model_job.owner_id)
    try:
        result = client.get(f"/api/v1/documents/{doc.id}/extractions")
        assert result.status_code == 200
        assert result.json()[0]["is_current"] is False
        assert result.json()[0]["revision"]["origin"] == "automatic"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("dataset,selected", [("development", None), ("development", "qwen"), ("acceptance", "qwen")])
@pytest.mark.parametrize("failure", [None, "invalid", "unknown", "budget", "budget_denied", "exception", "recovery_pause"])
def test_eval_cli_executes_full_frozen_plan_with_pg_doubles(db, client, model_job, monkeypatch, tmp_path, failure, selected, dataset):
    import sys
    from pathlib import Path

    from eval import compare
    workspace = "ws-vojr9kcccllpqein" if selected == "qwen" else None
    monkeypatch.setattr(settings, "BAILIAN_WORKSPACE_ID", workspace)
    monkeypatch.setattr(settings, "MODEL_EVALUATION_AUTHORIZED", True)
    monkeypatch.setattr(settings, "MODEL_SELECTION_VERIFIED", False)
    monkeypatch.setattr(settings, "DASHSCOPE_API_KEY", "offline-qwen")
    candidates = {}
    for provider, source in [("qwen", "https://help.aliyun.com/prices"), ("deepseek", "https://api-docs.deepseek.com/prices")]:
        candidates[provider] = {"model": "offline-protocol-test", "input_price": "1", "output_price": "2",
            "price_source": source, "price_date": "2026-12-09", "non_reasoning": True,
            "structured_output": True, "tools": True}
    monkeypatch.setattr(settings, "MODEL_EVALUATION_CANDIDATES", candidates)
    manifest = json.loads(Path(f"/app/samples/{dataset}/manifest.json").read_text())
    gold = json.loads(Path(f"/app/samples/{dataset}/gold.json").read_text())
    types = {g["id"]: g["document_type"] for g in gold}
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    items = []
    for file in manifest["files"]:
        if file["format"] == "xlsx":
            db.commit()
            from app.api.deps import get_current_user
            from app.main import app
            from app.models import User
            app.dependency_overrides[get_current_user] = lambda: db.get(User, model_job.owner_id)
            try:
                uploaded = client.post(f"/api/v1/documents/shipments/{model_job.shipment_id}",
                    data={"document_type": file["document_type"], "profile": "four_documents"},
                    files={"upload": (file["path"], (Path(f"/app/samples/{dataset}") / file["path"]).read_bytes())})
                assert uploaded.status_code == 202, uploaded.text
                uploaded_job = db.get(Job, UUID(uploaded.json()["job"]["id"]))
                assert uploaded_job.owner_id == model_job.owner_id
                assert uploaded_job.stage_results == {}  # No planted OCR/cell input.
                items.append({"id": file["id"], "job_id": str(uploaded_job.id)})
            finally:
                app.dependency_overrides.pop(get_current_user)
            continue
        job = Job(owner_id=model_job.owner_id, shipment_id=model_job.shipment_id,
            stage="structure", input_versions={"shipment": 1}, stage_results={"ocr": OCR})
        db.add(job)
        db.flush()
        doc = Document(shipment_id=job.shipment_id, job_id=job.id, profile="four_documents",
            document_type=types[file["id"]], storage_key=uuid4().hex, original_name=file["path"],
            media_type="image/png", size=1, sha256=file["sha256"])
        db.add(doc)
        db.flush()
        job.input_versions = {"shipment": 1, f"document:{doc.id}": 1}
        db.add(job)
        items.append({"id": file["id"], "job_id": str(job.id)})
    db.commit()
    if failure == "budget_denied":
        from app.domain.budget.service import current_month
        db.add(BudgetMonth(month=current_month(), spent_estimate=Decimal("40")))
        db.commit()
    bodies = {"qwen": [], "deepseek": []}
    def transport(req):
        provider = "deepseek" if req.url.host == "api.deepseek.com" else "qwen"
        body = json.loads(req.content)
        bodies[provider].append(body)
        if provider == "qwen" and len(bodies[provider]) == 1:
            if failure == "invalid":
                return response({"fields": []})
            if failure in {"unknown", "recovery_pause"}:
                return response(usage={})
            if failure == "budget":
                month = db.exec(select(BudgetMonth)).one()
                month.pause_reason = "actual_exceeded_reserve"
                db.add(month)
                db.commit()
            if failure == "exception":
                raise RuntimeError("unexpected boundary failure")
        if "tools" in body:
            data = json.loads(response().content)
            data["choices"][0] = {"finish_reason": "tool_calls", "message": {"tool_calls": [
                {"type": "function", "function": {"name": "read_current", "arguments": "{}"}}]}}
            return httpx.Response(200, json=data)
        source = json.loads(body["messages"][1]["content"])
        if "cells" in source:
            field = {**FIELD, "raw_value": source["cells"]["单证!B3"],
                "normalized_value": source["cells"]["单证!B3"],
                "evidence": {"kind": "cell", "sheet": "单证", "cell": "B3"}}
            return response({"fields": {"document_number": field}, "details": []})
        return response({"fields": {}, "details": []})
    install_transport(monkeypatch, transport)
    plan, output = tmp_path / "plan.json", tmp_path / "out.json"
    plan.write_text(json.dumps({"run_id": "double-cli", "items": items, "selected": selected, "dataset": dataset}))
    monkeypatch.setattr(sys, "argv", ["compare", "--plan", str(plan), "--output", str(output)])
    assert compare.main() == 2  # Executed, but empty model outputs fail the quality gate.
    report = json.loads(output.read_text())
    assert report["status"] == "BLOCKED" and report["winner"] is None
    assert settings.MODEL_SELECTION_VERIFIED is False
    if failure == "budget_denied":
        assert not bodies["qwen"] and not bodies["deepseek"]
        assert report["paused"] is True
    elif failure == "budget":
        assert len(bodies["qwen"]) == 1 and not bodies["deepseek"]
        assert report["paused"] is True
    else:
        assert len(bodies["qwen"]) == 56
        assert len(bodies["deepseek"]) == (56 if selected is None else 0)
        assert set(report["metrics"]) == ({"qwen", "deepseek"} if selected is None else {"qwen"})
        assert report["metrics"]["qwen"]["quality"]["by_format"]["xlsx"]["denominator"] > 0
        if failure is None and selected is None:
            assert [{k: v for k, v in body.items() if k != "enable_thinking"} for body in bodies["qwen"]] == bodies["deepseek"]
            assert all(body["enable_thinking"] is False for body in bodies["qwen"])
            for provider in ("qwen", "deepseek"):
                cell_requests = [json.loads(b["messages"][1]["content"]) for b in bodies[provider] if "tools" not in b]
                assert sum("cells" in request for request in cell_requests) == 4
            xlsx_ids = {f["id"] for f in manifest["files"] if f["format"] == "xlsx"}
            for provider in ("qwen", "deepseek"):
                extracted = [r for r in report["metrics"][provider]["receipts"]
                    if r["id"] in xlsx_ids and r["mode"] == "extract"]
                assert len(extracted) == 4 and all(not r.get("failure") for r in extracted)
                # Only document_number was returned; real required-field validation must reject completeness.
                assert all(r["prediction"]["status"] == "needs_review" for r in extracted)
        else:
            assert report["metrics"]["qwen"]["eligible"] is False
    rows = db.exec(select(UsageReservation)).all()
    assert report["real_model_calls"] == len(rows)
    assert Decimal(report["metrics"]["qwen"]["cost"]) == sum(r.spent_estimate for r in rows if r.provider == "qwen")
    assert len(report["metrics"]["qwen"]["receipts"]) >= len(bodies["qwen"])
    expected_endpoint = (f"https://{workspace}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
                         if workspace else "https://dashscope.aliyuncs.com/compatible-mode/v1")
    for receipt in report["metrics"]["qwen"]["receipts"]:
        if receipt.get("reservation_id") is not None:
            assert receipt["endpoint"] == expected_endpoint

    if failure in {"unknown", "exception"}:
        assert rows[0].status == "uncertain" or any(r.status == "uncertain" for r in rows)
        assert Decimal(report["metrics"]["qwen"]["reserved"]) > 0
    if failure == "unknown":
        assert report["metrics"]["qwen"]["receipts"][0]["receipt"] == "offline-response"
    if failure == "invalid":
        assert report["metrics"]["qwen"]["receipts"][0]["receipt"] == "offline-response"
        assert report["metrics"]["qwen"]["receipts"][0]["failure"] == "invalid_output"
    # Same run is never replayed; both providers retain their receipts.
    counts = {p: len(b) for p, b in bodies.items()}
    if failure == "recovery_pause":
        month = db.exec(select(BudgetMonth)).one()
        month.pause_reason = "actual_exceeded_reserve"
        db.add(month)
        db.commit()
    ledger = {r.id: r.model_dump() for r in rows}
    months_before = {m.month: m.model_dump() for m in db.exec(select(BudgetMonth)).all()}
    for month in months_before.values():
        initial_spent = Decimal("40") if failure == "budget_denied" else Decimal("0")
        assert month["spent_estimate"] == initial_spent + sum(r.spent_estimate for r in rows if r.month == month["month"])
        assert month["reserved"] == sum(r.reserved for r in rows if r.month == month["month"])
    jobs_before = {j.id: j.model_dump() for j in db.exec(select(Job)).all()}
    assert compare.main() == 2
    assert {p: len(b) for p, b in bodies.items()} == counts
    recovered = json.loads(output.read_text())
    assert recovered["real_model_calls"] == len(rows)
    for provider in report["metrics"]:
        financial = recovered["metrics"][provider]
        provider_rows = [r for r in rows if r.provider == provider]
        assert Decimal(financial["cost"]) == sum(r.spent_estimate for r in provider_rows)
        assert Decimal(financial["reserved"]) == sum(r.reserved for r in provider_rows)
        assert financial["input_tokens"] == sum(r.input_tokens for r in provider_rows if r.input_tokens is not None)
        assert financial["output_tokens"] == sum(r.output_tokens for r in provider_rows if r.output_tokens is not None)
        assert {r["reservation_id"] for r in financial["receipts"] if r["reservation_id"]} == {str(r.id) for r in provider_rows}
    if failure == "recovery_pause":
        assert recovered["paused"] is True and recovered["winner"] is None
        assert recovered["metrics"]["qwen"]["usage_complete"] is False
        assert Decimal(recovered["metrics"]["qwen"]["reserved"]) > 0
    assert {r.id: r.model_dump() for r in db.exec(select(UsageReservation)).all()} == ledger
    assert {j.id: j.model_dump() for j in db.exec(select(Job)).all()} == jobs_before
    assert {m.month: m.model_dump() for m in db.exec(select(BudgetMonth)).all()} == months_before


@pytest.mark.parametrize("mutation", ["owner", "attempt", "lease", "version", "binding", "authorization"])
def test_candidate_permissions_are_not_weaker(db, model_job, monkeypatch, mutation):
    from app.domain.budget import gateway
    from app.domain.shipments.models import Shipment
    from app.models import User
    monkeypatch.setattr(settings, "MODEL_EVALUATION_AUTHORIZED", True)
    monkeypatch.setattr(settings, "MODEL_EVALUATION_CANDIDATES", {"deepseek": {
        "model": "offline-protocol-test", "input_price": "1", "output_price": "2",
        "price_source": "https://api-docs.deepseek.com/prices", "price_date": "2026-12-09",
        "non_reasoning": True, "structured_output": True, "tools": True}})
    job = db.get(Job, model_job.id)
    job.payload = {**job.payload, "_evaluation": {"provider": "deepseek", "run_id": "test", "mode": "extract"}}
    if mutation == "owner":
        owner = db.get(User, job.owner_id)
        owner.is_active = False
        db.add(owner)
    if mutation == "attempt":
        job.attempt += 1
    if mutation == "lease":
        job.heartbeat = datetime.now(UTC) - timedelta(minutes=3)
    if mutation == "version":
        source = db.get(Shipment, job.shipment_id)
        source.version += 1
        db.add(source)
    if mutation == "binding":
        job.payload = {**job.payload, "_evaluation": {}}
    if mutation == "authorization":
        monkeypatch.setattr(settings, "MODEL_EVALUATION_AUTHORIZED", False)
    db.add(job)
    db.commit()
    calls = []
    install_transport(monkeypatch, lambda req: calls.append(req) or response())
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        gateway.evaluate_job(db, job.id, gateway.WorkerExtraction(worker_id=model_job.worker_id,
            attempt=model_job.attempt), "deepseek", "test", "extract")
    assert not calls and not db.exec(select(UsageReservation)).all()


def test_revoking_calls_after_reserve_blocks_dispatch(db, client, model_job, monkeypatch):
    from app.domain.budget import service as budget
    reserve = budget.reserve_usage
    def revoke(*args, **kwargs):
        approved = reserve(*args, **kwargs)
        monkeypatch.setattr(settings, "MODEL_CALLS_AUTHORIZED", False)
        return approved
    monkeypatch.setattr(budget, "reserve_usage", revoke)
    calls = []
    install_transport(monkeypatch, lambda req: calls.append(req) or response())
    result = invoke(client, model_job)
    assert result.json()["error_category"] == "model_unavailable"
    assert not calls
    row = db.exec(select(UsageReservation)).one()
    assert row.status == "settled" and row.input_tokens == row.output_tokens == row.reserved == 0


def test_revocation_after_authorization_before_post_is_not_unsent(db, client, model_job, monkeypatch):
    from app.domain.budget import gateway
    from app.models import User
    original = httpx.Client
    calls = []
    def transport(req):
        calls.append(req)
        return response()
    def construct(**kwargs):
        # Client construction is after dispatch commit and strictly before client.post.
        row = db.exec(select(UsageReservation)).one()
        assert row.status == "uncertain"
        owner = db.get(User, model_job.owner_id)
        owner.is_active = False
        db.add(owner)
        db.commit()
        return original(transport=httpx.MockTransport(transport), **kwargs)
    monkeypatch.setattr(gateway, "provider_client", construct)
    result = invoke(client, model_job)
    assert len(calls) == 1
    assert result.json()["error_category"] == "owner_inactive"
    assert db.exec(select(UsageReservation)).one().status == "settled"
    assert len(db.get(Job, model_job.id, populate_existing=True).payload["_structure_history"]) == 1


def test_paid_stale_history_settles_original_month(db, client, model_job, monkeypatch):
    from app.domain.budget import service as budget
    from app.domain.shipments.models import Shipment
    monkeypatch.setattr(budget, "current_month", lambda: "2026-11")
    def transport(_req):
        monkeypatch.setattr(budget, "current_month", lambda: "2026-12")
        shipment = db.get(Shipment, model_job.shipment_id)
        shipment.version += 1
        db.add(shipment)
        db.commit()
        return response()
    install_transport(monkeypatch, transport)
    assert invoke(client, model_job).json()["error_category"] == "source_changed"
    row = db.exec(select(UsageReservation)).one()
    assert row.month == "2026-11" and row.status == "settled"
    month = db.get(BudgetMonth, "2026-11", populate_existing=True)
    assert month.reserved == 0 and month.spent_estimate == row.spent_estimate > 0
    assert db.get(BudgetMonth, "2026-12") is None


def test_real_frozen_cells_validate_without_ocr_and_upload_stays_strict(tmp_path):
    from pathlib import Path

    from fastapi import HTTPException
    from openpyxl import load_workbook

    from app.domain.budget.gateway import validated_structure
    from app.domain.documents.files import check_xlsx
    for path in Path("/app/samples/development/files").glob("*.xlsx"):
        kind = "invoice" if "invoice" in path.name else "packing_list"
        check_xlsx(path, kind)
        workbook = load_workbook(path, read_only=True)
        cells = {f"{s.title}!{c.coordinate}": str(c.value) for s in workbook for row in s for c in row if c.value is not None}
        workbook.close()
        field = {**FIELD, "raw_value": cells["单证!B3"], "normalized_value": cells["单证!B3"],
            "evidence": {"kind": "cell", "sheet": "单证", "cell": "B3"}}
        document = Document(id=uuid4(), document_type=kind, version=1)
        result = validated_structure(json.dumps({"fields": {"document_number": field}, "details": []}), document, None, cells)
        assert result["fields"]["document_number"]["evidence"]["kind"] == "cell"
        field["evidence"]["cell"] = "B4"
        invalid = validated_structure(json.dumps({"fields": {"document_number": field}, "details": []}), document, None, cells)
        assert invalid["fields"]["document_number"]["evidence"]["kind"] == "unknown"
        # Existing XML security checks still precede openpyxl for the frozen entry.
        from tests.api.test_files import replace_zip
        malformed = tmp_path / "formula.xlsx"
        malformed.write_bytes(replace_zip(path.read_bytes(), "xl/worksheets/sheet1.xml",
            b'<worksheet><sheetData><row><c r="A1"><f>1+1</f></c></row></sheetData></worksheet>'))
        with pytest.raises(HTTPException):
            check_xlsx(malformed, kind)


@pytest.mark.parametrize(
    "mode", ["ok", "stale", "inactive", "budget", "invalid", "timeout"]
)
def test_match_suggestion_budget_owner_version_pending(
    db, actor, model_job, monkeypatch, mode
):
    from app.domain.audits import service
    from app.domain.audits.schemas import RevisionPatch, SuggestionInput
    from app.domain.budget import service as budget
    from app.domain.budget.models import BudgetMonth
    from tests.domain.test_audits import field

    document = db.exec(select(Document).where(Document.job_id == model_job.id)).one()
    revision = service.save_revision(
        db,
        actor,
        document.id,
        1,
        RevisionPatch(
            fields={},
            details=[
                {
                    "id": "uncoded",
                    "fields": {"description": field("description", "商品A")},
                }
            ],
        ),
    )
    shipment = service.shipment_view(db, db.get(Shipment, model_job.shipment_id))
    original = shipment.model_dump(mode="json")
    sent = []

    def handler(request):
        sent.append(request)
        if mode == "timeout":
            raise httpx.ReadTimeout("offline", request=request)
        if mode == "stale":
            source = db.get(Shipment, shipment.id)
            source.trade_terms = "FOB"
            db.add(source)
            db.commit()
        if mode == "inactive":
            actor.is_active = False
            db.add(actor)
            db.commit()
        result = response(
            {
                "suggestions": [
                    {
                        "detail_ids": ["invented" if mode == "invalid" else "uncoded"],
                        "item_id": str(shipment.items[0].id),
                        "rationale": "Offline test translation",
                    }
                ]
            }
        )
        return result

    install_transport(monkeypatch, handler)
    if mode == "budget":
        db.add(
            BudgetMonth(
                month=budget.current_month(),
                spent_estimate=Decimal("40"),
                reserved=Decimal("0"),
            )
        )
        db.commit()
    data = SuggestionInput(
        revision_id=revision.id, shipment_version=shipment.version, request_id=uuid4()
    )
    if mode == "ok":
        suggestions = service.suggest_matches(db, actor, document.id, data)
        assert len(suggestions) == 1
        assert suggestions[0].method == "model" and not suggestions[0].confirmed
        assert suggestions[0].rationale == "Offline test translation"
        assert (
            service.shipment_view(db, db.get(Shipment, shipment.id)).model_dump(
                mode="json"
            )
            == original
        )
        assert not any(
            m.confirmed for m in service.list_matches(db, actor, shipment.id)
        )
        with pytest.raises(HTTPException) as error:
            service.suggest_matches(db, actor, document.id, data)
        assert error.value.status_code == 409
        assert len(sent) == 1
    else:
        with pytest.raises(HTTPException):
            service.suggest_matches(db, actor, document.id, data)
        assert not db.exec(
            select(
                __import__("app.domain.audits.models", fromlist=["ItemMatch"]).ItemMatch
            )
        ).all()
    reservations = db.exec(select(UsageReservation)).all()
    if mode == "budget":
        assert not sent and not reservations
    else:
        assert len(reservations) == 1
        assert reservations[0].status == (
            "uncertain" if mode == "timeout" else "settled"
        )


def test_match_suggestion_unconfigured_does_not_block_manual(db, actor, monkeypatch):
    from app.domain.audits import service
    from app.domain.audits.schemas import MatchInput, RevisionPatch, SuggestionInput
    from tests.domain.test_audits import revision, saved_document

    shipment, doc = saved_document(db, actor)
    rev = revision()
    saved = service.save_revision(
        db, actor, doc.id, 1, RevisionPatch(fields=rev.fields, details=rev.details)
    )
    monkeypatch.setattr(settings, "MODEL_CALLS_AUTHORIZED", False)
    with pytest.raises(HTTPException) as error:
        service.suggest_matches(
            db,
            actor,
            doc.id,
            SuggestionInput(
                revision_id=saved.id, shipment_version=1, request_id=uuid4()
            ),
        )
    assert error.value.status_code == 503
    proposal = service.propose_match(
        db,
        actor,
        doc.id,
        MatchInput(
            revision_id=saved.id,
            shipment_version=1,
            detail_ids=["line1"],
            item_id=shipment.items[0].id,
        ),
    )
    assert service.confirm_match(db, actor, proposal.id, 1).confirmed


@pytest.mark.parametrize("provider", ["qwen", "deepseek"])
def test_non_reasoning_request_is_explicit_for_bailian(provider, monkeypatch):
    from app.domain.budget.gateway import build_request
    monkeypatch.setattr(settings, "MODEL_PROVIDER", provider)
    body = build_request(OCR, "invoice")
    if provider == "qwen":
        assert body["enable_thinking"] is False
    else:
        assert "enable_thinking" not in body

@pytest.mark.parametrize("abstains", [True, False])
def test_qwen_production_extract_derives_values_and_keeps_automatic_payload(client, db, model_job, monkeypatch, abstains):
    for key, value in {
        "MODEL_PROVIDER": "qwen",
        "MODEL_NAME": "qwen-flash-2025-07-28",
        "MODEL_PRICE_SOURCE": "https://help.aliyun.com/zh/model-studio/qwen-flash",
        "DASHSCOPE_API_KEY": "offline-secret-never-use",
        "BAILIAN_WORKSPACE_ID": "ws-test",
    }.items():
        monkeypatch.setattr(settings, key, value)
    job = db.get(Job, model_job.id)
    ocr = deepcopy(OCR)
    ocr["pages"][0]["tokens"][0]["text"] = "2026/12/17"
    job.stage_results = {"ocr": ocr}
    db.add(job)
    db.commit()

    def transport(request):
        prompt = json.loads(request.content)["messages"][0]["content"]
        assert "raw-v2" in prompt and "normalized_value" not in prompt
        assert "including a missing SKU" in prompt and "empty or null raw_value" in prompt
        field = {"raw_value": "2026/12/17", "unit": None, "evidence": FIELD["evidence"]}
        evidence = {"kind": "unknown", "reason": "No visible SKU"} if abstains else FIELD["evidence"]
        missing_sku = {"raw_value": "", "unit": None, "evidence": evidence}
        return response({"fields": {"date": field},
                         "details": [{"id": "unmatched", "fields": {"description": field, "sku": missing_sku}}]})

    install_transport(monkeypatch, transport)
    assert invoke(client, model_job).status_code == 200
    db.expire_all()
    saved = db.get(Job, model_job.id)
    if not abstains:
        assert saved.status == "failed" and saved.error_category == "invalid_output"
        assert "structure" not in saved.stage_results
        return
    assert saved.stage == "audit" and saved.status == "pending"
    structure = saved.stage_results["structure"]
    assert structure["fields"]["date"]["normalized_value"] == "2026-12-17"
    assert structure["fields"]["date"]["evidence"] == FIELD["evidence"]
    assert "prediction" not in structure and "unit_links" not in structure
    assert "sku" not in structure["details"][0]["fields"]
    assert "details/unmatched/sku" in structure["needs_review"]

"""Offline HTTP doubles exercise the real PostgreSQL gateway, never model quality."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from sqlmodel import delete, select

from app.core.config import settings
from app.domain.budget.models import BudgetMonth, UsageReservation
from app.domain.documents.models import Document
from app.domain.jobs.models import Job
from app.domain.jobs.service import claim_job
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


def test_qwen_endpoint_and_successful_evidence(client, model_job, monkeypatch):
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
            == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
        )
        assert request.headers["Authorization"] == "Bearer offline-qwen-key"
        return response()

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


@pytest.mark.parametrize('mutation', ['version', 'new_attempt', 'inactive'])
def test_authorized_dispatch_retains_paid_history(db, client, model_job, monkeypatch, mutation):
    from app.domain.shipments.models import Shipment
    from app.models import User
    def transport(req):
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
    else:
        assert saved.status == 'failed'
        assert saved.error_category == ('source_changed' if mutation == 'version' else 'owner_inactive')

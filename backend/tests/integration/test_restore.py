"""Real PostgreSQL restore invariants; host scripts exercise the physical restore."""
from datetime import UTC, datetime

import pytest

from tests.domain.test_shipments import actor as actor_fixture
from tests.integration.test_model_boundary import model_job as model_job_fixture

actor = actor_fixture
model_job = model_job_fixture


@pytest.mark.parametrize("unknown_usage", [False, True])
def test_restart_restore_preserves_history_without_paid_retry(
    db, client, model_job, monkeypatch, unknown_usage,
):
    import importlib
    import json
    from copy import deepcopy
    from decimal import Decimal
    from uuid import uuid5

    import httpx
    from sqlmodel import select

    import app
    from app.domain.budget.models import BudgetMonth, UsageReservation
    from app.domain.jobs.models import Job
    from app.domain.recovery import interrupt_restored_jobs
    from tests.integration.test_model_boundary import install_transport

    # Load the unchanged worker alongside the API; only HTTP transports are replaced.
    monkeypatch.setattr(app, "__path__", [*app.__path__, "/app/worker/app"])
    jobs = importlib.import_module("app.jobs")
    extraction = importlib.import_module("app.extraction")
    monkeypatch.setenv("WORKER_API_TOKEN", "offline-internal-token")
    job_id = model_job.id
    job = db.get(Job, job_id)
    job.heartbeat = datetime.now(UTC)
    history = deepcopy(job.stage_results)
    db.add(job)
    if unknown_usage:
        db.add(BudgetMonth(month="2099-01", reserved=Decimal("1")))
        db.flush()
        db.add(UsageReservation(
            owner_id=job.owner_id,
            request_id=uuid5(job.id, "structure:" + json.dumps(job.input_versions, sort_keys=True)),
            month="2099-01",
            status="uncertain", estimated_input_tokens=1, max_output_tokens=1,
            provider="deepseek", model="offline-protocol", endpoint="https://invalid.local",
            timeout_seconds=1, input_price=Decimal("1"), output_price=Decimal("1"), reserved=Decimal("1")))
    db.commit()
    before_usage = [row.model_dump() for row in db.exec(select(UsageReservation)).all()]
    internal_calls, provider_calls = [], []

    def forbidden_provider(request):
        provider_calls.append(str(request.url))
        raise AssertionError("restored job attempted provider dispatch")

    install_transport(monkeypatch, forbidden_provider)

    def internal(request):
        assert str(request.url) == f"http://api:8000/api/v1/jobs/{job_id}/extract"
        internal_calls.append(request.url.path)
        result = client.post(request.url.path, headers={"X-Worker-Token": request.headers["X-Worker-Token"]},
                             json=json.loads(request.content))
        return httpx.Response(result.status_code, content=result.content)

    original_client = httpx.Client
    monkeypatch.setattr(extraction, "internal_client", lambda **kw: original_client(
        transport=httpx.MockTransport(internal), **kw))
    interrupt_restored_jobs(db)
    # Run the real loop before checking state: pending regressions must reach HTTP/fail.
    assert not jobs.run_one(), f"restored job executed: internal={internal_calls}, provider={provider_calls}"
    assert not jobs.run_one()
    assert internal_calls == provider_calls == []
    restored = db.get(Job, job_id, populate_existing=True)
    assert restored.status == "interrupted" and restored.error_category == "restore_interrupted"
    assert restored.stage_results == history
    assert [row.model_dump() for row in db.exec(select(UsageReservation)).all()] == before_usage

    # Positive control: pending MUST traverse run_one/context/internal API to the gateway.
    restored.status = "pending"
    db.add(restored)
    db.commit()
    assert jobs.run_one()
    assert len(internal_calls) == 1
    saved = db.get(Job, job_id, populate_existing=True)
    assert saved.status == "failed" and saved.stage_results == history
    if unknown_usage:
        assert provider_calls == []
        assert saved.error_category == "usage_unknown"
        assert [row.model_dump() for row in db.exec(select(UsageReservation)).all()] == before_usage
    else:
        assert len(provider_calls) == 1
    assert not jobs.run_one()


@pytest.mark.parametrize("relative", ["../outside", "/etc/passwd", "imports/../../escape"])
def test_recovery_rejects_unsafe_file_references(relative, tmp_path):
    from app.domain.recovery import checked_file
    with pytest.raises(ValueError, match="Unsafe"):
        checked_file(tmp_path, relative)


def test_recovery_detects_missing_and_corrupt_originals(tmp_path):
    import hashlib

    from app.domain.recovery import verify_file
    original = b"synthetic upload"
    digest = hashlib.sha256(original).hexdigest()
    with pytest.raises(ValueError, match="Missing"):
        verify_file(tmp_path, "original", digest)
    (tmp_path / "original").write_bytes(original)
    assert verify_file(tmp_path, "original", digest) == digest
    (tmp_path / "original").write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash"):
        verify_file(tmp_path, "original", digest)


def test_snapshot_hashes_content_not_only_row_counts(db, actor, monkeypatch):
    from app.domain import recovery
    from app.domain.recovery import snapshot
    from app.domain.shipments.cases import copy_case
    from app.domain.shipments.models import Shipment
    # File verification has its own real-file test; older suite fixtures use temp roots.
    monkeypatch.setattr(recovery, "verify_file", lambda root, relative, expected: expected)
    shipment = copy_case(db, actor, "small-parcel")
    before = snapshot(db)
    row = db.get(Shipment, shipment.id)
    row.sender = "synthetic changed sender"
    db.add(row)
    db.commit()
    after = snapshot(db)
    assert before["tables"]["shipment"]["count"] == after["tables"]["shipment"]["count"]
    assert before["tables"]["shipment"]["sha256"] != after["tables"]["shipment"]["sha256"]

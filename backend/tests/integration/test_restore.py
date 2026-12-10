"""Real PostgreSQL restore invariants; host scripts exercise the physical restore."""
from datetime import UTC, datetime

import pytest

from tests.domain.test_shipments import actor as actor_fixture

actor = actor_fixture


def test_restart_restore_preserves_history_without_paid_retry(db, actor, monkeypatch):
    from decimal import Decimal

    from app.domain.budget.models import BudgetMonth, UsageReservation
    from app.domain.jobs.models import Job
    from app.domain.jobs.service import claim_job
    from app.domain.recovery import interrupt_restored_jobs
    from app.domain.shipments.cases import copy_case

    shipment = copy_case(db, actor, "normal")
    job = Job(owner_id=actor.id, shipment_id=shipment.id, stage="structure",
              status="running", heartbeat=datetime.now(UTC), worker_id="lost",
              input_versions={"shipment": shipment.version},
              stage_results={"ocr": {"tokens": [{"text": "retained"}]}})
    db.add(job)
    month = BudgetMonth(month="2099-01", reserved=Decimal("1"))
    db.merge(month)
    db.flush()
    usage = UsageReservation(owner_id=actor.id, request_id=job.id, month=month.month,
                             status="uncertain", estimated_input_tokens=1, max_output_tokens=1,
                             provider="deepseek", model="offline-protocol", endpoint="https://invalid.local",
                             timeout_seconds=1, input_price=Decimal("1"), output_price=Decimal("1"), reserved=Decimal("1"))
    db.add(usage)
    db.commit()
    job_id, usage_id = job.id, usage.id
    calls = []
    from app.domain.budget import gateway
    monkeypatch.setattr(gateway, "provider_client", lambda *a, **kw: calls.append(kw))
    interrupt_restored_jobs(db)
    db.expire_all()
    restored = db.get(Job, job_id)
    assert restored.status == "interrupted"  # fresh heartbeat must also be fenced
    assert restored.stage_results["ocr"]["tokens"][0]["text"] == "retained"
    assert db.get(UsageReservation, usage_id).status == "uncertain"
    # No pending jobs from this test may become eligible for dispatch.
    assert restored.id != getattr(claim_job(db, "restarted-worker"), "id", None)
    assert calls == []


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

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from sqlmodel import Session, delete

from app.core.db import engine
from tests.domain.test_shipments import actor as _actor
from tests.domain.test_shipments import shipment_input

actor = _actor


@pytest.fixture(autouse=True)
def isolated_queue(db):
    from app.domain.jobs.models import Job

    db.rollback()
    db.exec(delete(Job))
    db.commit()
    yield
    db.rollback()
    db.exec(delete(Job))
    db.commit()


def test_claim_once_and_recheck_source(db, actor):
    from app.domain.jobs.models import Job
    from app.domain.jobs.schemas import StageResult
    from app.domain.jobs.service import (
        claim_job,
        complete_stage,
        enqueue_job,
        interrupt_stale,
        retry_job,
    )
    from app.domain.shipments.models import Shipment
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    job = enqueue_job(db, actor, shipment.id, "ocr", {"shipment": 1})
    barrier = Barrier(2)

    def claim(n):
        with Session(engine) as s:
            barrier.wait()
            return claim_job(s, f"worker-{n}")

    with ThreadPoolExecutor(2) as pool:
        claimed = list(pool.map(claim, range(2)))
    assert sum(j is not None and j.id == job.id for j in claimed) == 1
    running = next(j for j in claimed if j is not None)
    result = StageResult(
        worker_id=running.worker_id,
        attempt=running.attempt,
        stage="ocr",
        payload={"tokens": []},
    )
    saved = complete_stage(db, job.id, result)
    assert saved.status == "pending"
    assert saved.completed_stages == ["ocr"]
    running = claim_job(db, "next-worker")
    row = db.get(Job, job.id, populate_existing=True)
    row.heartbeat = datetime.now(UTC) - timedelta(minutes=10)
    db.add(row)
    db.commit()
    interrupt_stale(db)
    row = db.get(Job, job.id, populate_existing=True)
    assert row.status == "interrupted"
    retried = retry_job(db, actor, job.id)
    assert retried.completed_stages == saved.completed_stages
    assert retried.stage == "structure"
    running = claim_job(db, "retry-worker")
    source = db.get(Shipment, shipment.id)
    source.version += 1
    db.add(source)
    db.commit()
    stale = complete_stage(
        db,
        job.id,
        StageResult(
            worker_id=running.worker_id,
            attempt=running.attempt,
            stage="structure",
            payload={"fields": {}},
        ),
    )
    assert stale.is_current is False
    disabled = enqueue_job(db, actor, shipment.id, "ocr", {"shipment": 2})
    actor.is_active = False
    db.add(actor)
    db.commit()
    claim_job(db, "disabled-worker")
    assert db.get(Job, disabled.id, populate_existing=True).status == "failed"


def test_job_contract_is_versioned():
    import json
    from pathlib import Path

    schema = json.loads(Path("/app/contracts/job-v1.schema.json").read_text())
    assert schema["properties"]["schema_version"]["const"] == 1
    assert {
        "job_id",
        "owner_id",
        "shipment_id",
        "input_versions",
        "stage",
        "payload",
    } <= set(schema["required"])


def test_lease_rejection_failure_retry_and_success(db, actor):
    import pytest
    from fastapi import HTTPException

    from app.domain.jobs.models import Job
    from app.domain.jobs.schemas import StageResult
    from app.domain.jobs.service import (
        claim_job,
        complete_stage,
        enqueue_job,
        fail_job,
        get_job,
        heartbeat_job,
        retry_job,
    )
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    job = enqueue_job(db, actor, shipment.id, "ocr", {"shipment": 1})
    running = claim_job(db, "one")
    assert running.id == job.id
    with pytest.raises(HTTPException) as denied:
        heartbeat_job(db, job.id, "stranger", running.attempt)
    assert denied.value.status_code == 409
    db.rollback()
    assert heartbeat_job(db, job.id, "one", running.attempt).status == "running"
    failed = fail_job(db, job.id, "one", running.attempt, "usage_unknown")
    assert failed.error_category == "usage_unknown"
    assert claim_job(db, "automatic") is None
    assert retry_job(db, actor, job.id).status == "pending"
    next_run = claim_job(db, "two")
    with pytest.raises(HTTPException):
        complete_stage(
            db,
            job.id,
            StageResult(
                worker_id="one", attempt=running.attempt, stage="ocr", payload={}
            ),
        )
    db.rollback()
    result = complete_stage(
        db,
        job.id,
        StageResult(
            worker_id="two",
            attempt=next_run.attempt,
            stage="ocr",
            payload={"text": "fixture only"},
        ),
    )
    assert result.completed_stages == ["ocr"]
    for stage in ("structure", "audit"):
        active = claim_job(db, "two")
        result = complete_stage(
            db,
            job.id,
            StageResult(
                worker_id="two",
                attempt=active.attempt,
                stage=stage,
                payload={"fixture": True},
            ),
        )
    assert result.status == "succeeded"
    assert result.completed_stages == ["ocr", "structure", "audit"]
    assert get_job(db, actor, job.id).status == "succeeded"
    assert claim_job(db, "automatic") is None
    assert db.get(Job, job.id).attempt == 4


def test_stale_before_claim_and_disabled_completion(db, actor):
    from app.domain.jobs.models import Job
    from app.domain.jobs.schemas import StageResult
    from app.domain.jobs.service import claim_job, complete_stage, enqueue_job
    from app.domain.shipments.models import Shipment
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    queued = enqueue_job(db, actor, shipment.id, "ocr", {"shipment": 1})
    source = db.get(Shipment, shipment.id)
    source.version = 2
    db.add(source)
    db.commit()
    assert claim_job(db, "worker") is None
    assert (
        db.get(Job, queued.id, populate_existing=True).error_category
        == "source_changed"
    )
    job = enqueue_job(db, actor, shipment.id, "ocr", {"shipment": 2})
    running = claim_job(db, "worker")
    actor.is_active = False
    db.add(actor)
    db.commit()
    result = complete_stage(
        db,
        job.id,
        StageResult(
            worker_id="worker",
            attempt=running.attempt,
            stage="ocr",
            payload={"history": True},
        ),
    )
    assert result.status == "failed"
    assert result.error_category == "owner_inactive"
    assert result.stage_results["ocr"] == {"history": True}


def test_claim_skips_locked_owner_and_does_not_deadlock(db, actor):
    from app.domain.jobs.service import claim_job, enqueue_job
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment
    from app.models import User

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    job = enqueue_job(db, actor, shipment.id, "ocr", {"shipment": 1})
    db.rollback()
    with Session(engine) as locked:
        locked.get(User, actor.id, with_for_update=True)
        with Session(engine) as other:
            assert claim_job(other, "skip-owner") is None
    with Session(engine) as other:
        assert claim_job(other, "claim-after-unlock").id == job.id


def test_contract_json_roundtrip_and_document_version(db, actor):
    import json
    from decimal import Decimal
    from uuid import uuid4

    from fastapi import HTTPException

    from app.domain.documents.models import Document
    from app.domain.jobs.models import Job
    from app.domain.jobs.schemas import StageResult
    from app.domain.jobs.service import (
        claim_job,
        complete_stage,
        enqueue_job,
        envelope,
        retry_job,
    )
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    queued = enqueue_job(db, actor, shipment.id, "ocr", {"shipment": 1})
    job = db.get(Job, queued.id)
    doc = Document(
        shipment_id=shipment.id,
        job_id=job.id,
        profile="small_parcel",
        document_type="invoice",
        storage_key=uuid4().hex,
        original_name="fixture.pdf",
        media_type="application/pdf",
        size=1,
        sha256="0" * 64,
    )
    db.add(doc)
    db.flush()
    job.input_versions = {"shipment": 1, f"document:{doc.id}": 1}
    session_payload = {
        "uuid": str(uuid4()),
        "decimal": str(Decimal("1.20")),
        "utc": datetime.now(UTC).isoformat(),
    }
    job.payload = session_payload
    db.add(job)
    db.commit()
    wire = envelope(job)
    assert json.loads(json.dumps(wire)) == wire
    assert wire["schema_version"] == 1
    assert wire["payload"] == session_payload
    assert isinstance(wire["job_id"], str)
    running = claim_job(db, "doc-worker")
    doc.version = 2
    db.add(doc)
    db.commit()
    result = complete_stage(
        db,
        queued.id,
        StageResult(
            worker_id="doc-worker",
            attempt=running.attempt,
            stage="ocr",
            payload={"history": True},
        ),
    )
    assert not result.is_current
    assert result.status == "failed"
    assert result.stage_results["ocr"] == {"history": True}
    with pytest.raises(HTTPException) as error:
        retry_job(db, actor, job.id)
    assert error.value.status_code == 409

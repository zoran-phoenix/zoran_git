"""Synthetic acceptance seed and private state digest; no live model requests."""
import sys
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from pytest import MonkeyPatch
from sqlmodel import Session

from app import crud
from app.core.db import engine
from app.domain.audits.schemas import RevisionPatch
from app.domain.audits.service import create_audit, save_revision
from app.domain.budget.models import BudgetMonth, UsageReservation
from app.domain.documents.files import store_document
from app.domain.drafts import service as drafts
from app.domain.jobs.models import Job
from app.domain.jobs.service import claim_job
from app.domain.quotes.service import create_quote
from app.domain.shipments.cases import copy_case
from app.domain.tracking.service import advance_demo
from app.models import UserCreate
from tests.integration.test_drafts import protocol, run_job


def seed(session):
    owner = crud.create_user(session=session, user_create=UserCreate(
        email=f"recovery-{uuid4()}@example.com", password=uuid4().hex))
    owner.must_change_password = False
    session.add(owner)
    session.commit()
    shipment = copy_case(session, owner, "delayed")
    create_quote(session, owner, shipment.id)
    tracking = advance_demo(session, owner, shipment.id, 97, uuid4())
    image = Path("/app/samples/development/ocr-smoke/invoice.png").read_bytes()
    document = store_document(session, owner, shipment.id,
                             UploadFile(filename="synthetic.png", file=BytesIO(image)), "invoice", "small_parcel")
    # Preserve user-reviewed revisions and audit history, no fabricated extraction.
    patch = RevisionPatch(fields={}, details=[])
    save_revision(session, owner, document.id, 1, patch)
    create_audit(session, owner, shipment.id)
    save_revision(session, owner, document.id, 2, patch)
    create_audit(session, owner, shipment.id)
    alert = next(a for a in tracking.alerts if a.closed_at is None)
    confirmation = drafts.confirm_notification(session, owner, alert.id, alert.version, tracking.tracking_version, "en")
    # Only external HTTP replaced; real consent, budget, job and append-only draft services.
    with MonkeyPatch.context() as monkeypatch:
        protocol(monkeypatch)
        result = run_job(session, owner, confirmation)
    assert result.status == "succeeded"
    draft = drafts.list_drafts(session, owner, shipment.id)[0]
    drafts.edit_draft(session, owner, draft.id, draft.version, "Synthetic edited notice; no sending.")
    month = "2099-12"
    budget = session.get(BudgetMonth, month, with_for_update=True)
    if budget is None:
        budget = BudgetMonth(month=month, reserved=Decimal("0"), pause_reason="usage_unknown")
    budget.reserved += Decimal("1")
    session.add(budget)
    job = Job(owner_id=owner.id, shipment_id=shipment.id, stage="structure", status="running",
              input_versions={"shipment": shipment.version}, worker_id="old-installation",
              heartbeat=datetime.now(UTC), stage_results={"ocr": {"test_evidence": "retained"}})
    session.add(job)
    session.flush()
    session.add(UsageReservation(owner_id=owner.id, request_id=job.id, month=month,
        status="uncertain", estimated_input_tokens=1, max_output_tokens=1, provider="deepseek",
        model="offline-protocol", endpoint="https://invalid.local", timeout_seconds=1,
        input_price=Decimal("1"), output_price=Decimal("1"), reserved=Decimal("1")))
    session.commit()
    sys.stdout.write("Synthetic recovery seed persisted; external HTTP protocol double only\n")


def verify(session):
    from sqlmodel import select

    from app.domain.budget import gateway

    jobs = session.exec(select(Job).where(Job.worker_id == "old-installation")).all()
    assert jobs and all(job.status == "interrupted" for job in jobs)
    assert any(job.error_category == "restore_interrupted" for job in jobs)
    for job in jobs:
        usage = session.exec(select(UsageReservation).where(UsageReservation.request_id == job.id)).one()
        assert usage.status == "uncertain" and usage.reserved > 0
    calls = []
    with MonkeyPatch.context() as patch:
        patch.setattr(gateway, "provider_client", lambda *args, **kwargs: calls.append(kwargs))
        eligible = claim_job(session, "restart-proof")
        assert eligible is None or eligible.id not in {job.id for job in jobs}
    assert calls == []
    sys.stdout.write("Restored/restarted: interrupted unknown paid jobs, retained uncertain reserves, 0 automatic paid dispatch\n")


if __name__ == "__main__":
    with Session(engine) as session:
        if sys.argv[1:] == ["seed"]:
            seed(session)
        elif sys.argv[1:] == ["verify"]:
            verify(session)
        else:
            raise SystemExit("Expected seed or verify")

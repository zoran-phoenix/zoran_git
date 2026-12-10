"""Browser-only offline worker driver. Never imported by product code."""

import sys
from uuid import UUID

from sqlmodel import Session

from app.core.db import engine
from app.domain.budget.gateway import WorkerExtraction
from app.domain.drafts.service import generate_job
from app.domain.jobs.models import Job
from app.models import User
from tests.integration.test_drafts import protocol


def main():
    from pytest import MonkeyPatch

    with MonkeyPatch.context() as monkeypatch:
        protocol(monkeypatch)
        with Session(engine) as session:
            job = session.get(Job, UUID(sys.argv[1]))
            owner = session.get(User, job.owner_id, with_for_update=True)
            assert owner.is_active and job.stage == "draft" and job.status == "pending"
            from app.domain.shipments.models import Shipment

            session.get(Shipment, job.shipment_id, with_for_update=True)
            session.refresh(job, with_for_update=True)
            from datetime import UTC, datetime

            job.status, job.worker_id, job.attempt, job.heartbeat = (
                "running",
                "browser-protocol",
                1,
                datetime.now(UTC),
            )
            session.add(job)
            session.commit()
            result = generate_job(
                session,
                job.id,
                WorkerExtraction(worker_id="browser-protocol", attempt=1),
            )
            assert result.status == "succeeded", result.error_category


if __name__ == "__main__":
    main()

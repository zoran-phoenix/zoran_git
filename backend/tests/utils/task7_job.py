"""Trusted test-only transitions; never registered as HTTP routes."""

import sys
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlmodel import Session

from app.core.db import engine
from app.domain.jobs.models import Job
from app.domain.jobs.service import claim_job, fail_job, interrupt_stale


def main():
    job_id, action = UUID(sys.argv[1]), sys.argv[2]
    with Session(engine) as session:
        claimed = claim_job(session, "e2e-worker")
        assert claimed is not None and claimed.id == job_id
        if action == "failed":
            fail_job(
                session, job_id, claimed.worker_id, claimed.attempt, "model_unavailable"
            )
        elif action == "interrupted":
            job = session.get(Job, job_id)
            job.heartbeat = datetime.now(UTC) - timedelta(minutes=10)
            session.add(job)
            session.commit()
            interrupt_stale(session)
        else:
            raise ValueError("Unsupported transition")


if __name__ == "__main__":
    main()

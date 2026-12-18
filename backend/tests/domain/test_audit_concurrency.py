from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event, text
from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.domain.audits import service
from app.domain.audits.schemas import MatchInput, RevisionPatch, SuggestionInput
from app.domain.documents.files import list_documents
from app.models import User
from tests.domain.test_audits import actor as audit_actor
from tests.domain.test_audits import revision, saved_document

actor = audit_actor


@pytest.mark.parametrize("operation", ["list", "revision", "confirm", "audit", "reports"])
def test_suggestions_concurrent_with_document_requests(db, actor, monkeypatch, operation):
    """An actual blocked PG transaction must finish without a lock-upgrade cycle."""
    shipment, document = saved_document(db, actor)
    initial = revision()
    patch = RevisionPatch(fields=initial.fields, details=initial.details)
    saved = service.save_revision(db, actor, document.id, 1, patch)
    proposal = service.propose_match(
        db, actor, document.id,
        MatchInput(revision_id=saved.id, shipment_version=1,
                   detail_ids=["line1"], item_id=shipment.items[0].id),
    )
    actor_id, shipment_id, document_id = actor.id, shipment.id, document.id
    service.create_audit(db, actor, shipment_id)
    request = SuggestionInput(revision_id=saved.id, shipment_version=1, request_id=uuid4())
    db.rollback()
    monkeypatch.setattr(settings, "MODEL_CALLS_AUTHORIZED", False)
    locked, resume, competitor_started = Event(), Event(), Event()
    pids = {}

    def run(suggestions):
        with Session(engine) as session:
            session.execute(text("SET statement_timeout = '12s'"))
            session.execute(text("SET lock_timeout = '8s'"))
            pids[suggestions] = session.execute(text("SELECT pg_backend_pid()")).scalar_one()
            user = session.get(User, actor_id)
            if suggestions:
                paused = False

                def pause_after_first_lock(_conn, _cursor, statement, _parameters, _context, _many):
                    nonlocal paused
                    if not paused and "FOR " in statement:
                        paused = True
                        locked.set()
                        assert resume.wait(6), "observer did not release first lock"

                connection = session.connection()
                event.listen(connection, "after_cursor_execute", pause_after_first_lock)
                try:
                    if operation == "reports":
                        # Reverse the order to cover the report reader's lock upgrade.
                        return [r.is_current for r in service.list_audits(session, user, shipment_id)]
                    with pytest.raises(HTTPException) as error:
                        service.suggest_matches(session, user, document_id, request)
                    assert error.value.status_code == 503
                    return "unconfigured"
                finally:
                    event.remove(connection, "after_cursor_execute", pause_after_first_lock)
            competitor_started.set()
            if operation == "reports":
                with pytest.raises(HTTPException) as error:
                    service.suggest_matches(session, user, document_id, request)
                assert error.value.status_code == 503
                return "unconfigured"
            if operation == "list":
                return [d.id for d in list_documents(session, user, shipment_id)]
            if operation == "revision":
                return service.save_revision(session, user, document_id, 2, patch).document_version
            if operation == "confirm":
                return service.confirm_match(session, user, proposal.id, 1).confirmed
            return service.create_audit(session, user, shipment_id).is_current

    with ThreadPoolExecutor(max_workers=2) as pool:
        suggestion = pool.submit(run, True)
        try:
            assert locked.wait(5), "suggestion did not acquire its first lock"
            competitor = pool.submit(run, False)
            assert competitor_started.wait(5)
            deadline = monotonic() + 4
            with Session(engine) as observer:
                while True:
                    blockers = observer.execute(
                        text("SELECT pg_blocking_pids(:pid)"), {"pid": pids[False]}
                    ).scalar_one()
                    if pids[True] in blockers:
                        break
                    assert monotonic() < deadline, "competitor never blocked on suggestion"
                    observer.rollback()
        finally:
            resume.set()
        assert suggestion.result(timeout=12) == ([True] if operation == "reports" else "unconfigured")
        expected = {"list": [document_id], "revision": 3, "confirm": True, "audit": True, "reports": "unconfigured"}
        assert competitor.result(timeout=12) == expected[operation]

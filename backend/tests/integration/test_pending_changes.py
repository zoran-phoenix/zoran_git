from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.db import engine
from app.domain.shipments.models import ShipmentRevision
from app.domain.shipments.schemas import ShipmentInput
from app.domain.shipments.service import create_shipment, get_shipment
from app.models import User
from tests.domain.test_shipments import actor as shipment_actor
from tests.domain.test_shipments import shipment_input

actor = shipment_actor


def test_confirm_once_under_race_and_no_patch_override(db, actor, client):
    from app.domain.assistant.changes import confirm_change, preview_change
    from app.domain.assistant.schemas import ShipmentChange

    original = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    preview = preview_change(db, actor, original.id, 1, ShipmentChange(expected_days=7))
    assert get_shipment(db, actor, original.id).version == 1
    assert preview.old_value["expected_days"] == 10
    assert preview.new_value["expected_days"] == 7
    assert preview.expires_at - preview.created_at == timedelta(minutes=15)
    actor_id, pending_id = actor.id, preview.id
    db.rollback()
    barrier = Barrier(2)

    def confirm():
        with Session(engine) as session:
            user = session.get(User, actor_id)
            session.exec(text("SET LOCAL statement_timeout = '8000'"))
            barrier.wait(timeout=5)
            return confirm_change(session, user, pending_id)

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(confirm) for _ in range(2)]
        first, repeated = [future.result(timeout=12) for future in futures]
    assert first == repeated
    assert first.result_id == repeated.result_id
    assert len(db.exec(select(ShipmentRevision).where(ShipmentRevision.shipment_id == original.id)).all()) == 1
    assert get_shipment(db, actor, original.id).version == 2
    db.rollback()
    from app.core.security import create_access_token

    headers = {"Authorization": f"Bearer {create_access_token(actor.id, timedelta(minutes=5), credential_version=actor.credential_version)}"}
    response = client.post("/api/v1/pending-changes/confirm", headers=headers,
        json={"pending_change_id": str(preview.id), "patch": {"expected_days": 1}})
    assert response.status_code == 422


def test_expiry_boundary_stale_and_successful_replay(db, actor, monkeypatch):
    from app.domain.assistant import changes
    from app.domain.assistant.schemas import ShipmentChange

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    now = datetime.now(UTC)
    monkeypatch.setattr(changes, "utc_now", lambda: now)
    preview = changes.preview_change(db, actor, shipment.id, 1, ShipmentChange(expected_days=7))
    competing = changes.preview_change(db, actor, shipment.id, 1, ShipmentChange(expected_days=8))
    first = changes.confirm_change(db, actor, preview.id)
    with pytest.raises(HTTPException) as error:
        changes.confirm_change(db, actor, competing.id)
    assert error.value.status_code == 409
    db.rollback()
    expiring = changes.preview_change(db, actor, shipment.id, 2, ShipmentChange(expected_days=9))
    monkeypatch.setattr(changes, "utc_now", lambda: now + timedelta(minutes=15))
    with pytest.raises(HTTPException) as error:
        changes.confirm_change(db, actor, expiring.id)
    assert error.value.status_code == 409
    db.rollback()
    assert changes.confirm_change(db, actor, preview.id) == first


def test_invalid_packing_saves_nothing(db, actor):
    from app.domain.assistant.changes import preview_change
    from app.domain.assistant.models import PendingChange
    from app.domain.assistant.schemas import ItemChange, ShipmentChange

    original = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    count = len(db.exec(select(PendingChange)).all())
    with pytest.raises(RequestValidationError):
        preview_change(db, actor, original.id, 1,
            ShipmentChange(items={original.items[0].id: ItemChange(quantity="11")}))
    db.rollback()
    assert get_shipment(db, actor, original.id) == original
    assert len(db.exec(select(PendingChange)).all()) == count
    assert not db.exec(select(ShipmentRevision).where(ShipmentRevision.shipment_id == original.id)).all()


@pytest.mark.parametrize("field", ["owner_id", "id", "permissions", "budget", "demo_now", "tracking_history", "url", "order_reference", "currency"])
def test_forbidden_patch_fields(field):
    from pydantic import ValidationError

    from app.domain.assistant.schemas import ShipmentChange

    with pytest.raises(ValidationError):
        ShipmentChange.model_validate({field: str(uuid4())})


def test_selective_invalidation_and_decimal_package_api(db, actor, client):
    from app.core.security import create_access_token
    from app.domain.assistant.changes import confirm_change, preview_change
    from app.domain.assistant.schemas import ShipmentChange
    from app.domain.audits.service import create_audit, list_audits
    from app.domain.quotes.service import create_quote, get_quotes, select_quote

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    quote = create_quote(db, actor, shipment.id)
    select_quote(db, actor, quote.id, 1, quote.recommended_channel_id)
    create_audit(db, actor, shipment.id)
    preview = preview_change(db, actor, shipment.id, 1, ShipmentChange(expected_days=8))
    assert preview.invalidation == ["quotes", "selection"]
    confirm_change(db, actor, preview.id)
    assert list_audits(db, actor, shipment.id)[0].is_current
    assert get_quotes(db, actor, shipment.id)[0].stale
    assert get_quotes(db, actor, shipment.id)[0].selection.stale
    db.rollback()
    headers = {"Authorization": f"Bearer {create_access_token(actor.id, timedelta(minutes=5), actor.credential_version)}"}
    response = client.post("/api/v1/pending-changes/preview", headers=headers, json={
        "target_id": str(shipment.packages[0].id), "expected_version": 2,
        "patch": {"kind": "package", "actual_weight_kg": "2.12345678"}})
    assert response.status_code == 200, response.text
    pending_id = response.json()["id"]
    assert get_shipment(db, actor, shipment.id).version == 2
    db.rollback()
    saved = client.post("/api/v1/pending-changes/confirm", headers=headers, json={"pending_change_id": pending_id})
    assert saved.status_code == 200, saved.text
    assert saved.json()["invalidation"] == ["quotes", "selection", "audits"]
    assert next(p for p in saved.json()["snapshot"]["packages"] if p["id"] == str(shipment.packages[0].id))["actual_weight_kg"] == "2.12345678"
    assert not list_audits(db, actor, shipment.id)[0].is_current


def test_document_normalization_revision_binding_and_no_shipment_write(db, actor):
    from app.domain.assistant.changes import confirm_change, preview_change
    from app.domain.assistant.schemas import DocumentChange, DocumentFieldChange
    from app.domain.audits.schemas import RevisionPatch
    from app.domain.audits.service import (
        create_audit,
        list_audits,
        revisions,
        save_revision,
    )
    from tests.domain.test_audits import field, saved_document

    shipment, document = saved_document(db, actor)
    initial = save_revision(db, actor, document.id, 1, RevisionPatch(fields={"total_amount": field("total_amount", "10.00")}, details=[]))
    create_audit(db, actor, shipment.id)
    patch = DocumentChange(revision_id=initial.id, fields={"total_amount": DocumentFieldChange(raw_value="２０.００")})
    preview = preview_change(db, actor, document.id, 2, patch)
    assert preview.new_value["fields"]["total_amount"]["normalized_value"] == "20"
    assert len(revisions(db, actor, document.id)) == 1
    assert list_audits(db, actor, shipment.id)[0].is_current
    result = confirm_change(db, actor, preview.id)
    assert result.version == 3
    assert get_shipment(db, actor, shipment.id) == shipment
    assert not list_audits(db, actor, shipment.id)[0].is_current
    assert len(revisions(db, actor, document.id)) == 2
    with pytest.raises(HTTPException) as error:
        preview_change(db, actor, document.id, 3, patch)
    assert error.value.status_code == 409
    db.rollback()


@pytest.mark.parametrize("restriction,status", [("is_active", 401), ("must_change_password", 403), ("credential_version", 401)])
def test_latest_identity_checked_even_for_successful_replay(db, actor, restriction, status):
    from app.domain.assistant.changes import confirm_change, preview_change
    from app.domain.assistant.schemas import ShipmentChange

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    preview = preview_change(db, actor, shipment.id, 1, ShipmentChange(expected_days=7))
    result = confirm_change(db, actor, preview.id)
    user_id = actor.id
    db.refresh(actor)
    db.expunge(actor)
    db.rollback()
    with Session(engine) as session:
        user = session.get(User, user_id)
        setattr(user, restriction, False if restriction == "is_active" else 1)
        session.add(user)
        session.commit()
    with pytest.raises(HTTPException) as error:
        confirm_change(db, actor, preview.id)
    assert error.value.status_code == status
    db.rollback()
    assert result.version == 2


def test_other_owner_and_admin_have_no_bypass(db, actor):
    from app import crud
    from app.domain.assistant.changes import confirm_change, preview_change
    from app.domain.assistant.schemas import ShipmentChange
    from app.models import UserCreate

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    pending = preview_change(db, actor, shipment.id, 1, ShipmentChange(expected_days=7))
    for admin in (False, True):
        other = crud.create_user(session=db, user_create=UserCreate(email=f"{uuid4()}@example.com", password=uuid4().hex, is_superuser=admin))
        other.must_change_password = False
        db.add(other)
        db.commit()
        for operation in (lambda other=other: preview_change(db, other, shipment.id, 1, ShipmentChange(expected_days=8)), lambda other=other: confirm_change(db, other, pending.id)):
            with pytest.raises(HTTPException) as error:
                operation()
            assert error.value.status_code == 404
            db.rollback()


def test_different_confirmations_same_source_race(db, actor):
    from app.domain.assistant.changes import confirm_change, preview_change
    from app.domain.assistant.schemas import ShipmentChange

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    pending = [preview_change(db, actor, shipment.id, 1, ShipmentChange(expected_days=days)) for days in (7, 8)]
    actor_id = actor.id
    ids = [p.id for p in pending]
    db.rollback()
    barrier = Barrier(2)

    def confirm(identifier):
        with Session(engine) as session:
            user = session.get(User, actor_id)
            session.exec(text("SET LOCAL statement_timeout = '8000'"))
            barrier.wait(timeout=5)
            try:
                return confirm_change(session, user, identifier).version
            except HTTPException as error:
                return error.status_code

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(confirm, identifier) for identifier in ids]
        assert sorted(f.result(timeout=12) for f in futures) == [2, 409]
    assert len(db.exec(select(ShipmentRevision).where(ShipmentRevision.shipment_id == shipment.id)).all()) == 1


def test_valid_multi_item_packing_and_failure_rolls_back_confirmation(db, actor, monkeypatch):
    from app.domain.assistant import changes
    from app.domain.assistant.models import PendingChange
    from app.domain.assistant.schemas import ItemChange, ShipmentChange

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    preview = changes.preview_change(db, actor, shipment.id, 1, ShipmentChange(
        items={item.id: ItemChange(quantity="12.00000001") for item in shipment.items},
        allocations={row.id: "12.00000001" for row in shipment.allocations}))
    original_commit = changes.commit

    def fail_commit(_session):
        raise RuntimeError("commit boundary failure")

    monkeypatch.setattr(changes, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="commit boundary"):
        changes.confirm_change(db, actor, preview.id)
    db.rollback()
    assert get_shipment(db, actor, shipment.id) == shipment
    assert db.get(PendingChange, preview.id, populate_existing=True).result is None
    assert not db.exec(select(ShipmentRevision).where(ShipmentRevision.shipment_id == shipment.id)).all()
    db.rollback()
    monkeypatch.setattr(changes, "commit", original_commit)
    result = changes.confirm_change(db, actor, preview.id)
    assert result.version == 2
    assert all(item["quantity"] == "12.00000001" for item in result.snapshot["items"])


def test_demo_time_never_controls_expiry(db, actor, monkeypatch):
    from app.domain.assistant import changes
    from app.domain.assistant.schemas import ShipmentChange
    from app.domain.tracking.models import TrackingClock

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    now = datetime.now(UTC)
    monkeypatch.setattr(changes, "utc_now", lambda: now)
    first = changes.preview_change(db, actor, shipment.id, 1, ShipmentChange(expected_days=7))
    clock = db.get(TrackingClock, shipment.id)
    clock.demo_now = now + timedelta(days=900)
    db.add(clock)
    db.commit()
    monkeypatch.setattr(changes, "utc_now", lambda: now + timedelta(minutes=15, microseconds=-1))
    assert changes.confirm_change(db, actor, first.id).version == 2
    second = changes.preview_change(db, actor, shipment.id, 2, ShipmentChange(expected_days=8))
    clock = db.get(TrackingClock, shipment.id)
    clock.demo_now = now - timedelta(days=900)
    db.add(clock)
    db.commit()
    monkeypatch.setattr(changes, "utc_now", lambda: now + timedelta(minutes=30, microseconds=-1))
    with pytest.raises(HTTPException) as error:
        changes.confirm_change(db, actor, second.id)
    assert error.value.status_code == 409
    db.rollback()


@pytest.mark.parametrize("bad", [None, "", "0", "-1", "NaN", "Infinity"])
def test_missing_and_invalid_decimal_rejected(bad):
    from pydantic import ValidationError

    from app.domain.assistant.schemas import PackageChange

    with pytest.raises(ValidationError):
        PackageChange(actual_weight_kg=bad)


def test_nested_extra_unknown_row_and_document_field_rejected(db, actor, client):
    from app.core.security import create_access_token

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    db.rollback()
    headers = {"Authorization": f"Bearer {create_access_token(actor.id, timedelta(minutes=5), actor.credential_version)}"}
    for patch in (
        {"kind": "shipment", "items": {str(shipment.items[0].id): {"sku": "changed"}}},
        {"kind": "shipment", "packages": {str(shipment.packages[0].id): {"id": str(uuid4())}}},
        {"kind": "shipment", "allocations": {str(shipment.allocations[0].id): None}},
        {"kind": "shipment", "items": {str(uuid4()): {"name_cn": "other"}}},
        {"kind": "shipment", "expected_days": None},
    ):
        response = client.post("/api/v1/pending-changes/preview", headers=headers,
            json={"target_id": str(shipment.id), "expected_version": 1, "patch": patch})
        assert response.status_code == 422, response.text
    assert get_shipment(db, actor, shipment.id) == shipment


def test_document_unknown_fields_and_revision_change_rejected(db, actor):
    from app.domain.assistant.changes import confirm_change, preview_change
    from app.domain.assistant.schemas import DocumentChange, DocumentFieldChange
    from app.domain.audits.schemas import RevisionPatch
    from app.domain.audits.service import save_revision
    from tests.domain.test_audits import field, saved_document

    _, document = saved_document(db, actor)
    initial = save_revision(db, actor, document.id, 1, RevisionPatch(fields={"total_amount": field("total_amount", "10")}, details=[]))
    for name in ("owner_id", "url", "tracking_history", "budget"):
        with pytest.raises(HTTPException) as error:
            preview_change(db, actor, document.id, 2, DocumentChange(revision_id=initial.id, fields={name: DocumentFieldChange(raw_value="20")}))
        assert error.value.status_code == 422
        db.rollback()
    pending = preview_change(db, actor, document.id, 2, DocumentChange(revision_id=initial.id, fields={"total_amount": DocumentFieldChange(raw_value="20")}))
    save_revision(db, actor, document.id, 2, RevisionPatch(fields={"total_amount": field("total_amount", "30")}, details=[]))
    with pytest.raises(HTTPException) as error:
        confirm_change(db, actor, pending.id)
    assert error.value.status_code == 409
    db.rollback()


@pytest.mark.parametrize("operation", ["revision", "reports", "shipment"])
def test_confirmation_and_business_service_lock_order(db, actor, operation):
    from threading import Event
    from time import monotonic

    from sqlalchemy import event

    from app.domain.assistant.changes import confirm_change, preview_change
    from app.domain.assistant.schemas import DocumentChange, DocumentFieldChange
    from app.domain.audits import service
    from app.domain.audits.schemas import RevisionPatch
    from app.domain.shipments.service import update_shipment
    from tests.domain.test_audits import field, saved_document

    shipment, document = saved_document(db, actor)
    initial = service.save_revision(db, actor, document.id, 1, RevisionPatch(fields={"total_amount": field("total_amount", "10")}, details=[]))
    preview = preview_change(db, actor, document.id, 2, DocumentChange(revision_id=initial.id, fields={"total_amount": DocumentFieldChange(raw_value="20")}))
    actor_id, document_id, shipment_id, pending_id = actor.id, document.id, shipment.id, preview.id
    from app.domain.assistant.changes import shipment_input as as_input

    data = ShipmentInput.model_validate(as_input(shipment))
    data.expected_days = 9
    db.rollback()
    locked, release, started = Event(), Event(), Event()
    pids = {}

    def execute(confirmation):
        with Session(engine) as session:
            session.execute(text("SET statement_timeout = '12s'"))
            session.execute(text("SET lock_timeout = '8s'"))
            pids[confirmation] = session.execute(text("SELECT pg_backend_pid()")).scalar_one()
            user = session.get(User, actor_id)
            if confirmation:
                paused = False

                def pause(_conn, _cursor, statement, _parameters, _context, _many):
                    nonlocal paused
                    if not paused and "FOR UPDATE" in statement:
                        paused = True
                        assert '"user"' in statement
                        locked.set()
                        assert release.wait(6)

                connection = session.connection()
                event.listen(connection, "after_cursor_execute", pause)
                try:
                    return confirm_change(session, user, pending_id).version
                finally:
                    event.remove(connection, "after_cursor_execute", pause)
            started.set()
            if operation == "reports":
                return service.list_audits(session, user, shipment_id)
            if operation == "shipment":
                return update_shipment(session, user, shipment_id, 1, data).version
            return service.save_revision(session, user, document_id, 3, RevisionPatch(fields={"total_amount": field("total_amount", "30")}, details=[])).document_version

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(execute, True)
        try:
            assert locked.wait(5)
            second = pool.submit(execute, False)
            assert started.wait(5)
            deadline = monotonic() + 4
            with Session(engine) as observer:
                while True:
                    blockers = observer.execute(text("SELECT pg_blocking_pids(:pid)"), {"pid": pids[False]}).scalar_one()
                    if pids[True] in blockers:
                        break
                    assert monotonic() < deadline
                    observer.rollback()
        finally:
            release.set()
        assert first.result(timeout=12) == 3
        assert second.result(timeout=12) == {"reports": [], "shipment": 2, "revision": 4}[operation]

from uuid import uuid4

import pytest

from app.domain.documents.normalization import normalize_value
from app.domain.documents.schemas import ExtractedField, ExtractionRevisionView
from tests.domain.test_shipments import actor as shipment_actor
from tests.domain.test_shipments import shipment_input

actor = shipment_actor


def saved_document(db, actor):
    from app.domain.documents.models import Document
    from app.domain.jobs.models import Job
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import create_shipment

    shipment = create_shipment(db, actor, ShipmentInput(**shipment_input()))
    job = Job(
        owner_id=actor.id,
        shipment_id=shipment.id,
        stage="structure",
        input_versions={"shipment": 1},
    )
    db.add(job)
    db.flush()
    doc = Document(
        shipment_id=shipment.id,
        job_id=job.id,
        profile="small_parcel",
        document_type="invoice",
        storage_key=uuid4().hex,
        original_name="manual.png",
        media_type="image/png",
        size=1,
        sha256="0" * 64,
    )
    db.add(doc)
    db.commit()
    return shipment, doc


def test_revision_preserves_history_and_selective_audit_invalidation(db, actor):
    from app.domain.audits.schemas import RevisionPatch
    from app.domain.audits.service import (
        create_audit,
        list_audits,
        revisions,
        save_revision,
    )
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import update_shipment

    shipment, doc = saved_document(db, actor)
    rev = revision()
    patch = RevisionPatch(fields=rev.fields, details=rev.details)
    first = save_revision(db, actor, doc.id, 1, patch)
    report = create_audit(db, actor, shipment.id)
    assert report.is_current
    raw = shipment.model_dump(
        exclude={"id", "owner_id", "version", "quote_version", "total_amount"}
    )
    for allocation in raw["allocations"]:
        del allocation["sku"]
    data = ShipmentInput(**raw)
    data.expected_days += 1
    changed = update_shipment(db, actor, shipment.id, 1, data)
    assert list_audits(db, actor, shipment.id)[0].is_current
    save_revision(db, actor, doc.id, 2, patch)
    assert not list_audits(db, actor, shipment.id)[0].is_current
    assert len(revisions(db, actor, doc.id)) == 2
    assert first.version == 1
    from app.domain.shipments.service import get_shipment

    assert get_shipment(db, actor, shipment.id).version == changed.version


def test_revision_owner_admin_no_bypass_and_stale_version(db, actor):
    from fastapi import HTTPException

    from app import crud
    from app.domain.audits.schemas import RevisionPatch
    from app.domain.audits.service import save_revision
    from app.models import UserCreate

    shipment, doc = saved_document(db, actor)
    other = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=f"{uuid4()}@example.com", password=uuid4().hex, is_superuser=True
        ),
    )
    other.must_change_password = False
    db.add(other)
    db.commit()
    patch = RevisionPatch(fields=revision().fields, details=[])
    with pytest.raises(HTTPException) as error:
        save_revision(db, other, doc.id, 1, patch)
    assert error.value.status_code == 404
    db.rollback()
    save_revision(db, actor, doc.id, 1, patch)
    with pytest.raises(HTTPException) as error:
        save_revision(db, actor, doc.id, 1, patch)
    assert error.value.status_code == 409
    db.rollback()


def test_concurrent_revision_has_one_winner(db, actor):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi import HTTPException
    from sqlmodel import Session

    from app.core.db import engine
    from app.domain.audits.schemas import RevisionPatch
    from app.domain.audits.service import save_revision
    from app.models import User

    _, doc = saved_document(db, actor)
    actor_id, doc_id = actor.id, doc.id
    db.rollback()
    barrier = Barrier(2)

    def save():
        with Session(engine) as session:
            user = session.get(User, actor_id)
            barrier.wait()
            try:
                return save_revision(
                    session, user, doc_id, 1, RevisionPatch(fields={}, details=[])
                ).version
            except HTTPException as error:
                return error.status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: save(), range(2))) == [1, 409]


def field(name, value, unit=None):
    return ExtractedField(
        raw_value=value,
        normalized_value=normalize_value(name, value, unit),
        unit=unit,
        evidence={"kind": "unknown", "reason": "人工录入，原文位置未知"},
    )


def revision(kind="invoice", total="10.04", quantity="10", unit="pcs"):
    fields = (
        {}
        if kind == "packing_list"
        else {
            "currency": field("currency", "USD"),
            "trade_basis": field("trade_basis", "DAP"),
            "total_amount": field("total_amount", total),
        }
    )
    return ExtractionRevisionView(
        id=uuid4(),
        document_id=uuid4(),
        document_type=kind,
        document_version=1,
        version=1,
        modified_by=None,
        origin="automatic",
        fields=fields,
        details=[
            {
                "id": "line1",
                "fields": {
                    "quantity": field("quantity", quantity, unit),
                    "unit": field("unit", unit),
                    **(
                        {
                            "unit_price": field("unit_price", "1.005"),
                            "line_amount": field("line_amount", "10.05"),
                        }
                        if kind == "invoice"
                        else {}
                    ),
                },
            }
        ],
    )


def test_own_arithmetic_runs_before_cross_document_match():
    from app.domain.audits.rules import run_audit
    from app.domain.audits.schemas import AuditInput

    findings = run_audit(
        AuditInput(
            profile="small_parcel", revisions=[revision(), revision("packing_list")]
        )
    )
    status = {f.rule: f.status for f in findings}
    assert status["invoice.arithmetic"] == "difference"
    assert status["invoice.items"] == "not_executed"
    assert status["packing_list.amount"] == "not_applicable"
    assert status["bill_of_lading.presence"] == "not_applicable"


@pytest.mark.parametrize(
    "total,expected",
    [("10.05", "passed"), ("10.04", "difference"), ("10.06", "difference")],
)
def test_cent_threshold_and_half_up(total, expected):
    from app.domain.audits.rules import run_audit
    from app.domain.audits.schemas import AuditInput

    rev = revision(total=total)
    from app.domain.documents.schemas import TokenEvidence

    for _, value in rev._field_paths():
        value.evidence = TokenEvidence(
            kind="tokens", page=1, token_ids=["offline-structure-fixture"]
        )
    findings = run_audit(AuditInput(profile="four_documents", revisions=[rev]))
    assert (
        next(f for f in findings if f.rule == "invoice.arithmetic").status == expected
    )
    assert (
        next(f for f in findings if f.rule == "customs_declaration.presence").status
        != "passed"
    )


def test_missing_arithmetic_input_is_not_passed():
    from app.domain.audits.rules import run_audit
    from app.domain.audits.schemas import AuditInput

    rev = revision()
    del rev.details[0].fields["unit_price"]
    findings = run_audit(AuditInput(profile="small_parcel", revisions=[rev]))
    assert (
        next(f for f in findings if f.rule == "invoice.arithmetic").status
        == "needs_review"
    )


def test_manual_match_is_version_bound_and_invalidates_report(db, actor):
    from fastapi import HTTPException

    from app.domain.audits.schemas import MatchInput, RevisionPatch
    from app.domain.audits.service import (
        confirm_match,
        create_audit,
        list_audits,
        propose_match,
        save_revision,
    )

    shipment, doc = saved_document(db, actor)
    rev = revision()
    saved = save_revision(
        db, actor, doc.id, 1, RevisionPatch(fields=rev.fields, details=rev.details)
    )
    match = propose_match(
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
    assert not match.confirmed
    report = create_audit(db, actor, shipment.id)
    assert (
        next(f for f in report.findings if f.rule == "invoice.items").status
        == "not_executed"
    )
    confirmed = confirm_match(db, actor, match.id, 1)
    assert confirmed.confirmed and confirmed.version == 2
    assert not list_audits(db, actor, shipment.id)[0].is_current
    with pytest.raises(HTTPException) as error:
        confirm_match(db, actor, match.id, 1)
    assert error.value.status_code == 409
    db.rollback()


def test_units_currency_and_missing_item_are_independent(db, actor):
    from app.domain.audits.rules import run_audit
    from app.domain.audits.schemas import AuditInput, ItemMatchView

    shipment, doc = saved_document(db, actor)
    rev = revision(unit="carton")
    rev.fields["currency"] = field("currency", "CNY")
    match = ItemMatchView(
        id=uuid4(),
        document_id=rev.document_id,
        revision_id=rev.id,
        version=1,
        shipment_version=1,
        detail_ids=["line1"],
        item_id=shipment.items[0].id,
        confirmed=True,
        method="manual",
    )
    findings = run_audit(
        AuditInput(
            profile="small_parcel", shipment=shipment, revisions=[rev], matches=[match]
        )
    )
    status = {f.rule: f.status for f in findings}
    assert status["invoice.currency"] == "difference"
    assert status["invoice.amount"] == "needs_review"
    assert status["invoice.items"] == "difference"
    assert status[f"invoice.quantity:{shipment.items[0].sku}"] == "needs_review"


def test_api_manual_revision_and_audit_owner(client, db, actor):
    from datetime import timedelta

    from app.core.security import create_access_token

    shipment, doc = saved_document(db, actor)
    headers = {
        "Authorization": "Bearer "
        + create_access_token(
            actor.id,
            expires_delta=timedelta(minutes=5),
            credential_version=actor.credential_version,
        )
    }
    rev = revision()
    payload = {
        "expected_version": 1,
        "patch": {
            "fields": {k: v.model_dump() for k, v in rev.fields.items()},
            "details": [d.model_dump() for d in rev.details],
        },
    }
    response = client.post(
        f"/api/v1/audits/documents/{doc.id}/revisions", headers=headers, json=payload
    )
    assert response.status_code == 200
    assert response.json()["origin"] == "manual"
    result = client.post(
        f"/api/v1/audits/shipments/{shipment.id}?profile=small_parcel", headers=headers
    )
    assert result.status_code == 200
    assert result.json()["is_current"]
    assert (
        client.get(
            f"/api/v1/audits/documents/{doc.id}/evidence", headers=headers
        ).status_code
        == 200
    )


def test_audit_stage_uses_local_revision_without_model(db, actor):
    from datetime import UTC, datetime

    from app.domain.audits.schemas import RevisionPatch
    from app.domain.audits.service import audit_job, save_revision
    from app.domain.budget.gateway import WorkerExtraction
    from app.domain.jobs.models import Job

    shipment, doc = saved_document(db, actor)
    save_revision(
        db,
        actor,
        doc.id,
        1,
        RevisionPatch(fields=revision().fields, details=revision().details),
    )
    job = db.get(Job, doc.job_id)
    job.stage = "audit"
    job.status = "running"
    job.worker_id = "offline"
    job.attempt = 1
    job.heartbeat = datetime.now(UTC)
    job.input_versions = {"shipment": shipment.version, f"document:{doc.id}": 2}
    db.add(job)
    db.commit()
    result = audit_job(db, job.id, WorkerExtraction(worker_id="offline", attempt=1))
    assert result.status == "succeeded"
    assert "audit" in result.completed_stages
    assert result.stage_results["audit"]["findings"]


def test_fabricated_cell_evidence_rejected(db, actor):
    from fastapi import HTTPException

    from app.domain.audits.schemas import RevisionPatch
    from app.domain.audits.service import save_revision

    _, doc = saved_document(db, actor)
    value = field("total_amount", "1")
    from app.domain.documents.schemas import CellEvidence

    value.evidence = CellEvidence(kind="cell", sheet="invented", cell="A1")
    with pytest.raises(HTTPException) as error:
        save_revision(
            db,
            actor,
            doc.id,
            1,
            RevisionPatch(fields={"total_amount": value}, details=[]),
        )
    assert error.value.status_code == 422
    db.rollback()


def test_four_document_case_is_independent_and_owner_bound(db, actor):
    from app.domain.audits.service import create_audit
    from app.domain.shipments.cases import copy_case

    shipment = copy_case(db, actor, "four-documents")
    report = create_audit(db, actor, shipment.id, "four_documents")
    assert report.profile == "four_documents"
    assert (
        next(
            f for f in report.findings if f.rule == "customs_declaration.presence"
        ).status
        == "difference"
    )


def test_unknown_sku_extra_row_reports_difference_after_known_matches(db, actor):
    from app.domain.audits.rules import run_audit
    from app.domain.audits.schemas import AuditInput

    shipment, _ = saved_document(db, actor)
    rev = revision()
    rev.details[0].fields["sku"] = trusted(field("sku", "EXTRA"))
    result = run_audit(
        AuditInput(profile="small_parcel", shipment=shipment, revisions=[rev])
    )
    assert next(f for f in result if f.rule == "invoice.items").status == "difference"


def test_unknown_evidence_never_claims_arithmetic_passed():
    from app.domain.audits.rules import run_audit
    from app.domain.audits.schemas import AuditInput

    result = run_audit(
        AuditInput(profile="small_parcel", revisions=[revision(total="10.05")])
    )
    assert (
        next(f for f in result if f.rule == "invoice.arithmetic").status
        == "needs_review"
    )


def test_repeated_invoice_sku_needs_review(db, actor):
    from app.domain.audits.rules import run_audit
    from app.domain.audits.schemas import AuditInput

    shipment, _ = saved_document(db, actor)
    rev = revision()
    rev.details[0].fields["sku"] = field("sku", shipment.items[0].sku)
    rev.details.append(rev.details[0].model_copy(update={"id": "duplicate"}))
    result = run_audit(
        AuditInput(profile="small_parcel", shipment=shipment, revisions=[rev])
    )
    assert next(f for f in result if f.rule == "invoice.items").status == "needs_review"


def test_multibox_packing_aggregation_and_package_count(db, actor):
    from app.domain.audits.schemas import RevisionPatch
    from app.domain.audits.service import create_audit, save_revision
    from app.domain.documents.models import Document
    from app.domain.documents.schemas import TokenEvidence

    shipment, doc = saved_document(db, actor)
    row = db.get(Document, doc.id)
    row.document_type = "packing_list"
    db.add(row)
    db.commit()
    details = []
    for item in shipment.items:
        for package in shipment.packages:
            fields = {
                "sku": field("sku", item.sku),
                "description": field("description", item.name_en),
                "unit": field("unit", "pcs"),
                "packing_quantity": field("packing_quantity", "5", "pcs"),
                "package_number": field("package_number", package.reference),
            }
            for value in fields.values():
                value.evidence = TokenEvidence(
                    kind="tokens", page=1, token_ids=["source"]
                )
            details.append({"id": f"{item.sku}-{package.id}", "fields": fields})
    from app.domain.jobs.models import Job

    job = db.get(Job, doc.job_id)
    job.stage_results = {
        "ocr": {
            "pages": [
                {
                    "page": 1,
                    "tokens": [
                        {"id": "source", "text": "original", "bbox": [1, 1, 2, 2]}
                    ],
                }
            ]
        }
    }
    db.add(job)
    db.commit()
    count = field("package_count", "3", "carton")
    save_revision(
        db,
        actor,
        doc.id,
        1,
        RevisionPatch(fields={"package_count": count}, details=details),
    )
    report = create_audit(db, actor, shipment.id)
    status = {f.rule: f.status for f in report.findings}
    assert status["packing_list.quantity:A"] == "passed"
    assert status["packing_list.quantity:B"] == "passed"
    assert status["packing_list.package_count"] == "difference"


def test_structure_consumes_existing_history_without_paid_call(db, actor, monkeypatch):
    from datetime import UTC, datetime

    from app.domain.budget import gateway
    from app.domain.jobs.models import Job

    shipment, doc = saved_document(db, actor)
    job = db.get(Job, doc.job_id)
    result = {
        "schema_version": 1,
        "document_id": str(doc.id),
        "document_version": 1,
        "fields": {},
        "details": [],
        "missing_required": ["document_number"],
        "needs_review": [],
        "is_confirmed": False,
    }
    job.input_versions = {"shipment": 1, f"document:{doc.id}": 1}
    job.status, job.stage, job.worker_id, job.attempt = (
        "running",
        "structure",
        "local",
        2,
    )
    job.heartbeat = datetime.now(UTC)
    job.stage_results = {"ocr": {"schema_version": 1, "pages": []}}
    job.payload = {
        "_structure_history": [
            {
                "attempt": 1,
                "reservation_id": str(uuid4()),
                "input_versions": job.input_versions,
                "result": result,
            }
        ]
    }
    db.add(job)
    db.commit()

    def no_model(*_args, **_kwargs):
        pytest.fail("existing structure must not call model")

    monkeypatch.setattr(gateway, "configured_key", no_model)
    saved = gateway.extract_job(
        db, job.id, gateway.WorkerExtraction(worker_id="local", attempt=2)
    )
    assert saved.stage == "audit"
    assert saved.status == "pending"
    assert saved.stage_results["structure"] == result
    from uuid import uuid5

    from app.domain.audits.service import current_revision

    assert current_revision(db, doc).id == uuid5(job.id, "1")


def trusted(value):
    from app.domain.documents.schemas import TokenEvidence

    value.evidence = TokenEvidence(kind="tokens", page=1, token_ids=["source"])
    return value


@pytest.mark.parametrize("unknown", ["sku", "unit", "package_number"])
def test_match_dependencies_unknown_cannot_pass(db, actor, unknown):
    from app.domain.audits.schemas import RevisionPatch
    from app.domain.audits.service import create_audit, save_revision
    from app.domain.documents.models import Document
    from app.domain.jobs.models import Job

    shipment, doc = saved_document(db, actor)
    doc = db.get(Document, doc.id)
    doc.document_type = "packing_list"
    job = db.get(Job, doc.job_id)
    job.stage_results = {
        "ocr": {
            "pages": [
                {
                    "page": 1,
                    "tokens": [
                        {"id": "source", "text": "original", "bbox": [1, 1, 2, 2]}
                    ],
                }
            ]
        }
    }
    db.add(doc)
    db.add(job)
    db.commit()
    fields = {
        "sku": field("sku", "A"),
        "unit": field("unit", "pcs"),
        "packing_quantity": field("packing_quantity", "10", "pcs"),
        "package_number": field("package_number", "1"),
        "description": field("description", "Item A"),
    }
    for name, value in fields.items():
        if name != unknown:
            trusted(value)
    save_revision(
        db,
        actor,
        doc.id,
        1,
        RevisionPatch(fields={}, details=[{"id": "a", "fields": fields}]),
    )
    findings = create_audit(db, actor, shipment.id).findings
    assert not any(
        f.status == "passed" and (f.rule == "packing_list.items" or ":A" in f.rule)
        for f in findings
    )


def test_duplicate_does_not_hide_extra(db, actor):
    from app.domain.audits.rules import run_audit
    from app.domain.audits.schemas import AuditInput

    shipment, _ = saved_document(db, actor)
    rev = revision()
    rev.details[0].fields["sku"] = trusted(field("sku", "EXTRA"))
    rev.details.append(rev.details[0].model_copy(update={"id": "extra2"}))
    findings = run_audit(
        AuditInput(profile="small_parcel", shipment=shipment, revisions=[rev])
    )
    assert any(f.status == "difference" and f.values.get("extra") for f in findings)
    assert any(
        f.status == "needs_review" and f.values.get("duplicate") for f in findings
    )


def test_manual_match_survives_unrelated_change_and_can_replace_stale(db, actor):
    from app.domain.audits.schemas import MatchInput, RevisionPatch
    from app.domain.audits.service import (
        confirm_match,
        create_audit,
        list_audits,
        propose_match,
        save_revision,
    )
    from app.domain.shipments.schemas import ShipmentInput
    from app.domain.shipments.service import update_shipment

    shipment, doc = saved_document(db, actor)
    rev = revision()
    saved = save_revision(
        db, actor, doc.id, 1, RevisionPatch(fields=rev.fields, details=rev.details)
    )
    first = propose_match(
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
    confirm_match(db, actor, first.id, 1)
    report = create_audit(db, actor, shipment.id)
    raw = shipment.model_dump(
        exclude={"id", "owner_id", "version", "quote_version", "total_amount"}
    )
    for allocation in raw["allocations"]:
        del allocation["sku"]
    raw["expected_days"] += 1
    update_shipment(db, actor, shipment.id, 1, ShipmentInput(**raw))
    assert list_audits(db, actor, shipment.id)[0].is_current
    rerun = create_audit(db, actor, shipment.id)
    assert [(f.rule, f.status) for f in rerun.findings] == [
        (f.rule, f.status) for f in report.findings
    ]
    raw["items"][0]["name_en"] = "Changed product"
    update_shipment(db, actor, shipment.id, 2, ShipmentInput(**raw))
    assert not list_audits(db, actor, shipment.id)[0].is_current
    replacement = propose_match(
        db,
        actor,
        doc.id,
        MatchInput(
            revision_id=saved.id,
            shipment_version=3,
            detail_ids=["line1"],
            item_id=shipment.items[0].id,
        ),
    )
    assert confirm_match(db, actor, replacement.id, 1).confirmed


@pytest.mark.parametrize("cartons", [False, True])
def test_quantity_uses_normalization_and_verified_allocation(db, actor, cartons):
    from app.domain.audits.rules import run_audit
    from app.domain.audits.schemas import AuditInput, ItemMatchView

    shipment, _ = saved_document(db, actor)
    shipment.items.sort(key=lambda item: item.sku)
    shipment.items[0].unit = "件"
    rev = revision("packing_list")
    rev.details[0].fields = {
        name: trusted(value)
        for name, value in {
            "sku": field("sku", "A"),
            "unit": field("unit", "carton" if cartons else "pcs"),
            "packing_quantity": field(
                "packing_quantity",
                "1" if cartons else "10",
                "carton" if cartons else "pcs",
            ),
            "package_number": field("package_number", "1"),
            "description": field("description", "Item A"),
        }.items()
    }
    match = ItemMatchView(
        id=uuid4(),
        document_id=rev.document_id,
        revision_id=rev.id,
        version=1,
        shipment_version=1,
        detail_ids=["line1"],
        item_id=shipment.items[0].id,
        confirmed=True,
        method="manual",
    )
    findings = run_audit(
        AuditInput(
            profile="small_parcel", shipment=shipment, revisions=[rev], matches=[match]
        )
    )
    quantity = next(f for f in findings if f.rule == "packing_list.quantity:A")
    assert quantity.status == "passed"
    assert {e["field_path"] for e in quantity.evidence} >= {
        "details/line1/unit",
        "details/line1/sku",
    }
    assert all(e["document_id"] == str(rev.document_id) for e in quantity.evidence)


def test_raw_revision_normalizes_and_returns_field_422(client, db, actor):
    from datetime import timedelta

    from app.core.security import create_access_token
    from app.domain.documents.models import Document

    _, doc = saved_document(db, actor)
    doc = db.get(Document, doc.id)
    doc.document_type = "packing_list"
    db.add(doc)
    db.commit()
    headers = {
        "Authorization": "Bearer "
        + create_access_token(
            actor.id,
            expires_delta=timedelta(minutes=5),
            credential_version=actor.credential_version,
        )
    }
    payload = {
        "expected_version": 1,
        "patch": {
            "fields": {"gross_weight": field("gross_weight", "1000", "g").model_dump()},
            "details": [],
        },
    }
    payload["patch"]["fields"]["gross_weight"]["raw_value"] = "2000"
    payload["patch"]["fields"]["gross_weight"]["normalized_value"] = ""
    response = client.post(
        f"/api/v1/audits/documents/{doc.id}/revisions", headers=headers, json=payload
    )
    assert response.status_code == 200
    assert response.json()["fields"]["gross_weight"]["normalized_value"] == "2"
    payload["expected_version"] = 2
    payload["patch"]["fields"]["gross_weight"]["raw_value"] = "invalid"
    response = client.post(
        f"/api/v1/audits/documents/{doc.id}/revisions", headers=headers, json=payload
    )
    assert response.status_code == 422
    assert "gross_weight" in str(response.json()["detail"])

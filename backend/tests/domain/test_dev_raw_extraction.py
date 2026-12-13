"""Synthetic model outputs, no external calls or fixture labels."""
import hashlib
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlmodel import select

from app.core.config import settings
from app.domain.budget import gateway
from app.domain.budget.models import UsageReservation
from app.domain.documents import files, normalization
from app.domain.documents.models import Document
from app.domain.jobs.models import Job
from tests.integration.test_model_boundary import actor as _actor
from tests.integration.test_model_boundary import install_transport, response
from tests.integration.test_model_boundary import model_job as _model_job

actor = _actor
model_job = _model_job

DOC = SimpleNamespace(id=uuid4(), document_type="packing_list", version=1)


def sample(value="2.00", unit="kg", name="gross_weight"):
    ocr = {"schema_version": 1, "pages": [{"page": 1, "tables": [], "tokens": [
        {"id": "t1", "text": value, "bbox": [0, 0, 12, 12]}]}]}
    field = {"raw_value": value, "unit": unit, "evidence": {"kind": "tokens", "page": 1, "token_ids": ["t1"]}}
    return ocr, {"fields": {name: field}, "details": []}


@pytest.mark.parametrize("value,unit,expected", [("2.00", "kg", "2"), ("1250", "g", "1.25")])
def test_old_mismatch_remains_invalid_new_wire_derives_once(monkeypatch, value, unit, expected):
    ocr, payload = sample(value, unit)
    field = payload["fields"]["gross_weight"]
    field["normalized_value"] = value
    with pytest.raises(ValidationError, match="Normalized value does not match"):
        gateway.validated_structure(json.dumps(payload), DOC, ocr)
    with pytest.raises(ValidationError, match="extra_forbidden"):
        gateway.validated_structure(json.dumps(payload), DOC, ocr, raw_v2=True)
    del field["normalized_value"]
    calls = []
    normalize = normalization.normalize_value

    def counted(*args):
        calls.append(args)
        return normalize(*args)

    monkeypatch.setattr(normalization, "normalize_value", counted)
    result = gateway.validated_structure(json.dumps(payload), DOC, ocr, raw_v2=True)
    assert result["fields"]["gross_weight"] == {**field, "normalized_value": expected, "confidence": None}
    assert calls == [("gross_weight", value, unit)]
    assert result["missing_required"] and not result["needs_review"]


def test_strict_raw_schema_and_evidence():
    ocr, payload = sample("2026/3/5", None, "date")
    body = gateway.build_request(ocr, DOC.document_type, raw_v2=True)
    prompt = body["messages"][0]["content"]
    assert "normalized_value" not in prompt and "raw-v2" in prompt
    assert "normalized_value" in gateway.build_request(ocr, DOC.document_type)["messages"][0]["content"]
    field = payload["fields"]["date"]
    field["evidence"]["token_ids"] = ["missing"]
    result = gateway.validated_structure(json.dumps(payload), DOC, ocr, raw_v2=True)
    assert result["fields"]["date"]["normalized_value"] == "2026-03-05"
    assert result["needs_review"] == ["date"]
    assert result["fields"]["date"]["evidence"]["kind"] == "unknown"
    field["confidence"] = 1
    with pytest.raises(ValidationError):
        gateway.validated_structure(json.dumps(payload), DOC, ocr, raw_v2=True)


@pytest.mark.parametrize("case", ["bad_weight", "bad_field", "duplicate_rows", "untyped", "empty_unit"])
def test_invalid_raw_stays_invalid(case):
    ocr, payload = sample()
    field = payload["fields"]["gross_weight"]
    if case == "bad_field":
        payload["fields"] = {"total_amount": field}
    elif case == "duplicate_rows":
        payload["details"] = [{"id": "x", "fields": {}}] * 2
    elif case == "untyped":
        field["raw_value"] = 2
    elif case == "empty_unit":
        del field["unit"]
    else:
        field["unit"] = "lbs"
    with pytest.raises(ValidationError):
        gateway.validated_structure(json.dumps(payload), DOC, ocr, raw_v2=True)


def test_raw_details_are_canonical_and_retain_source_units():
    tokens = []

    def read(raw, unit=None):
        token_id = f"t{len(tokens)}"
        tokens.append({"id": token_id, "text": raw, "bbox": [0, 0, 10, 10]})
        return {"raw_value": raw, "unit": unit, "evidence": {"kind": "tokens", "page": 1, "token_ids": [token_id]}}

    header = {"document_number": read("PL-1"), "date": read("2026/3/5"), "shipper": read("A"),
              "consignee": read("B"), "package_count": read("1", "carton"),
              "gross_weight": read("1250", "g"), "net_weight": read("1.00", "kg")}
    detail = {"sku": read("0001"), "description": read("sample"), "quantity": read("2.00", "pcs"),
              "unit": read("pcs"), "package_number": read("1"), "packing_quantity": read("2", "pcs")}
    content = json.dumps({"fields": header, "details": [{"id": "row", "fields": detail}]})
    ocr = {"schema_version": 1, "pages": [{"page": 1, "tokens": tokens, "tables": []}]}
    result = gateway.validated_structure(content, DOC, ocr, raw_v2=True)
    assert result["details"][0]["fields"]["quantity"]["normalized_value"] == "2"
    assert result["prediction"]["status"] == "succeeded"
    assert result["prediction"]["details"][0]["sku"] == "0001"
    assert result["prediction"]["fields"]["gross_weight"] == {"value": "1250", "unit": "g"}


def test_raw_plan_scoped_to_explicit_development():
    from eval.compare import extraction_contract

    plan = {"dataset": "development", "selected": "qwen", "ocr_contract": "raw-v2"}
    assert extraction_contract(plan) == "raw-v2"
    assert extraction_contract({}) is None
    for override in ({"dataset": "other"}, {"dataset": None}, {"selected": None}, {"ocr_contract": "unknown"}):
        with pytest.raises(ValueError):
            extraction_contract(plan | override)


@pytest.mark.parametrize("mutation", ["ok", "wrong_hash", "wrong_split", "tools", "wrong_contract"])
def test_development_candidate_boundary(db, model_job, monkeypatch, tmp_path, mutation):
    monkeypatch.setattr(settings, "MODEL_EVALUATION_AUTHORIZED", True)
    monkeypatch.setattr(settings, "MODEL_SELECTION_VERIFIED", False)
    monkeypatch.setattr(settings, "DASHSCOPE_API_KEY", "offline-placeholder")
    monkeypatch.setattr(settings, "MODEL_EVALUATION_CANDIDATES", {"qwen": {
        "model": "offline-protocol-test", "input_price": "1", "output_price": "2",
        "price_source": "https://help.aliyun.com/zh/model-studio/qwen-flash", "price_date": "2026-12-11",
        "non_reasoning": True, "structured_output": True, "tools": True}})
    doc = db.exec(select(Document).where(Document.job_id == model_job.id)).one()
    manifest = {"version": 2, "split": "development", "files": [
        {"sha256": "1" * 64 if mutation == "wrong_hash" else doc.sha256,
         "document_type": doc.document_type, "format": "png"}]}
    data = json.dumps(manifest).encode()
    dev = tmp_path / "samples/development"
    dev.mkdir(parents=True)
    (dev / "manifest.json").write_bytes(data)
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval/manifest.json").write_text(json.dumps({
        "sets": {"development": {"manifest_sha256": hashlib.sha256(data).hexdigest()}}}))
    monkeypatch.setattr(files, "FROZEN_ROOT", tmp_path)
    mode = "tools" if mutation == "tools" else "extract"
    binding = {"provider": "qwen", "run_id": "unit-test", "mode": mode,
               "dataset": "other" if mutation == "wrong_split" else "development",
               "ocr_contract": "unknown" if mutation == "wrong_contract" else "raw-v2"}
    job = db.get(Job, model_job.id)
    job.payload = {**job.payload, "_evaluation": binding}
    db.add(job)
    db.commit()
    calls = []
    normalizations = []
    normalize = normalization.normalize_value

    def counted(*args):
        normalizations.append(args)
        return normalize(*args)

    def transport(req):
        calls.append(1)
        assert "raw-v2" in json.loads(req.content)["messages"][0]["content"]
        assert db.exec(select(UsageReservation)).one().status == "uncertain"
        return response({"fields": {"document_number": {"raw_value": "INV-001", "unit": None,
                         "evidence": {"kind": "tokens", "page": 1, "token_ids": ["t1"]}}}, "details": []})

    install_transport(monkeypatch, transport)
    monkeypatch.setattr(normalization, "normalize_value", counted)
    request = gateway.WorkerExtraction(worker_id=model_job.worker_id, attempt=model_job.attempt)
    if mutation != "ok":
        with pytest.raises(HTTPException):
            gateway.evaluate_job(db, job.id, request, "qwen", "unit-test", mode)
        assert not calls and not db.exec(select(UsageReservation)).all()
        return
    result = gateway.evaluate_job(db, job.id, request, "qwen", "unit-test", mode)
    assert calls == [1] and normalizations == [("document_number", "INV-001", None)]
    assert result["ocr_contract"] == "raw-v2"
    assert result["prediction"]["status"] == "needs_review"
    assert result["prediction"]["fields"] == {}
    assert db.exec(select(UsageReservation)).one().status == "settled"
    assert db.get(Job, job.id).payload["_evaluation_result"]["ocr_contract"] == "raw-v2"
    assert not settings.MODEL_SELECTION_VERIFIED
    with pytest.raises(HTTPException):
        gateway.evaluate_job(db, job.id, request, "qwen", "unit-test", mode)
    assert calls == [1]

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


@pytest.fixture
def packing_grid():
    tokens, cells = [], []

    def read(key, text, left, top, unit=None):
        tokens.append({"id": key, "text": text, "bbox": [left + 1, top + 1, left + 8, top + 8]})
        return {"raw_value": text, "unit": unit,
                "evidence": {"kind": "tokens", "page": 1, "token_ids": [key]}}

    read("label", "箱数 Cartons", 0, 0)
    count = read("count", "3", 20, 0)
    cells.append({"bbox": [0, 0, 40, 10], "text": "箱数 Cartons 3"})
    fields = {}
    for i, (key, heading, value) in enumerate([
        ("quantity", "数量 Qty", "12"), ("unit", "单位 Unit", "件"),
        ("package_number", "箱号 Pkg", "C"), ("packing_quantity", "装箱数 Packed", "12")
    ]):
        x = i * 10
        read(f"h{i}", heading, x, 10)
        fields[key] = read(key, value, x, 20, "pcs" if key == "quantity" else None)
        cells.extend([{"bbox": [x, 10, x + 10, 20], "text": heading},
                      {"bbox": [x, 20, x + 10, 30], "text": value}])
    fields["sku"] = read("sku", "A", 50, 20)
    fields["description"] = read("description", "Item", 60, 20)
    header = {"package_count": count, "document_number": read("document_number", "PL-1", 50, 0),
              "date": read("date", "2026-03-05", 60, 0), "shipper": read("shipper", "S", 70, 0),
              "consignee": read("consignee", "B", 80, 0), "gross_weight": read("gross", "1500", 90, 0, "g"),
              "net_weight": read("net", "1", 100, 0, "kg")}
    read("other", "件", 10, 30)
    cells.append({"bbox": [10, 30, 20, 40], "text": "件"})
    table = {"token_ids": [t["id"] for t in tokens], "cells": cells}
    page = {"page": 1, "tables": [table], "tokens": tokens}
    return page, {"fields": header, "details": [{"id": "item", "fields": fields}]}


def test_raw_units_use_number_location_and_keep_both_citations(packing_grid):
    page, data = packing_grid
    result = gateway.validated_structure(json.dumps(data), DOC, {"pages": [page]}, raw_v2=True)
    counted = result["fields"]["package_count"]
    packed = result["details"][0]["fields"]["packing_quantity"]
    assert (counted["unit"], packed["unit"]) == ("carton", "pcs")
    assert packed["raw_value"] == "12" and packed["evidence"]["token_ids"] == ["packing_quantity"]
    assert not result["needs_review"]
    assert result["unit_links"] == [
        {"page": 1, "value_token": "count", "unit_token": "label"},
        {"page": 1, "value_token": "packing_quantity", "unit_token": "unit"},
    ]
    assert result["prediction"]["status"] == "succeeded"
    assert result["prediction"]["details"][0]["fields"]["packing_quantity"] == {"value": "12", "unit": "pcs"}


def test_unrelated_table_does_not_change_explicit_units(packing_grid):
    page, data = packing_grid
    page["tables"][0]["token_ids"] = ["other"]
    data["fields"]["package_count"]["unit"] = "箱"
    data["details"][0]["fields"]["packing_quantity"]["unit"] = "件"
    result = gateway.validated_structure(json.dumps(data), DOC, {"pages": [page]}, raw_v2=True)
    assert result["prediction"]["status"] == "succeeded" and result["unit_links"] == []
    assert result["fields"]["package_count"]["unit"] == "箱"
    assert result["details"][0]["fields"]["packing_quantity"]["unit"] == "件"


def test_explicit_v1_does_not_infer_packing_units(packing_grid):
    page, data = packing_grid
    for fields in [data["fields"], data["details"][0]["fields"]]:
        for name, field in fields.items():
            field["normalized_value"] = normalization.normalize_value(name, field["raw_value"], field["unit"])
    result = gateway.validated_structure(json.dumps(data), DOC, {"pages": [page]})
    assert result["fields"]["package_count"]["unit"] is None
    assert result["details"][0]["fields"]["packing_quantity"]["unit"] is None
    assert "unit_links" not in result and not result["needs_review"]


@pytest.mark.parametrize("case", ["label", "other_cell", "two_cells", "conflicting_count", "other_row",
                                   "wrong_column", "wrong_header", "two_units", "missing_unit",
                                   "quantity_conflict", "packed_conflict", "unknown_source",
                                   "other_unit_column", "duplicate_label_cell", "explicit_conflict"])
def test_raw_units_without_unique_support_require_review(packing_grid, case):
    page, data = packing_grid
    count = data["fields"]["package_count"]
    fields = data["details"][0]["fields"]
    table = page["tables"][0]
    if case == "label":
        page["tokens"][0]["text"] = "毛重 kg"
    elif case == "other_cell":
        page["tokens"][0]["bbox"] = [0, 50, 8, 58]
    elif case == "two_cells":
        table["cells"].append(table["cells"][0].copy())
    elif case == "conflicting_count":
        count["unit"] = "件"
    elif case == "other_row":
        fields["unit"]["evidence"]["token_ids"] = ["other"]
    elif case == "wrong_column":
        fields["packing_quantity"]["evidence"]["token_ids"] = ["quantity"]
    elif case == "wrong_header":
        table["cells"][-3]["text"] = "毛重 kg"
    elif case == "two_units":
        page["tokens"].append({"id": "extra", "text": "箱", "bbox": [11, 21, 19, 29]})
        table["token_ids"].append("extra")
    elif case == "other_unit_column":
        table["cells"].append({"text": "箱", "bbox": [40, 20, 50, 30]})
        page["tokens"].append({"id": "extra", "text": "箱", "bbox": [41, 21, 49, 29]})
        table["token_ids"].append("extra")
    elif case == "duplicate_label_cell":
        table["cells"].append({"text": "箱数 Cartons", "bbox": [0, 0, 10, 10]})
    elif case == "explicit_conflict":
        fields["quantity"]["unit"] = "carton"
        fields["packing_quantity"]["unit"] = "pcs"
    elif case == "missing_unit":
        del fields["unit"]
    elif case == "quantity_conflict":
        fields["quantity"]["unit"] = "carton"
    elif case == "packed_conflict":
        fields["packing_quantity"]["unit"] = "carton"
    else:
        fields["unit"]["evidence"]["token_ids"] = ["missing"]
    result = gateway.validated_structure(json.dumps(data), DOC, {"pages": [page]}, raw_v2=True)
    if case in {"label", "other_cell", "two_cells", "conflicting_count", "duplicate_label_cell"}:
        assert "package_count" in result["needs_review"]
        assert result["fields"]["package_count"]["unit"] == count["unit"]
    else:
        assert "details/item/packing_quantity" in result["needs_review"]
        assert result["details"][0]["fields"]["packing_quantity"]["unit"] == fields["packing_quantity"]["unit"]
    assert result["prediction"]["status"] == "needs_review"
    assert len(result["unit_links"]) == 1


def test_raw_plan_scoped_to_explicit_development():
    from eval.compare import extraction_contract

    plan = {"dataset": "development", "selected": "qwen", "ocr_contract": "raw-v2"}
    assert extraction_contract(plan) == "raw-v2"
    assert extraction_contract({}) is None
    for override in ({"dataset": "other"}, {"dataset": None}, {"selected": None}, {"ocr_contract": "unknown"}):
        with pytest.raises(ValueError):
            extraction_contract(plan | override)


@pytest.mark.parametrize("mutation", ["ok", "packing", "wrong_hash", "wrong_split", "tools", "wrong_contract"])
def test_development_candidate_boundary(db, model_job, monkeypatch, tmp_path, mutation, packing_grid):
    monkeypatch.setattr(settings, "MODEL_EVALUATION_AUTHORIZED", True)
    monkeypatch.setattr(settings, "MODEL_SELECTION_VERIFIED", False)
    monkeypatch.setattr(settings, "DASHSCOPE_API_KEY", "offline-placeholder")
    monkeypatch.setattr(settings, "MODEL_EVALUATION_CANDIDATES", {"qwen": {
        "model": "offline-protocol-test", "input_price": "1", "output_price": "2",
        "price_source": "https://help.aliyun.com/zh/model-studio/qwen-flash", "price_date": "2026-12-11",
        "non_reasoning": True, "structured_output": True, "tools": True}})
    doc = db.exec(select(Document).where(Document.job_id == model_job.id)).one()
    if mutation == "packing":
        doc.document_type = "packing_list"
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
    if mutation == "packing":
        job.stage_results = {"ocr": {"schema_version": 1, "pages": [packing_grid[0]]}}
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
        if mutation == "packing":
            return response(packing_grid[1])
        return response({"fields": {"document_number": {"raw_value": "INV-001", "unit": None,
                         "evidence": {"kind": "tokens", "page": 1, "token_ids": ["t1"]}}}, "details": []})

    install_transport(monkeypatch, transport)
    monkeypatch.setattr(normalization, "normalize_value", counted)
    request = gateway.WorkerExtraction(worker_id=model_job.worker_id, attempt=model_job.attempt)
    if mutation not in {"ok", "packing"}:
        with pytest.raises(HTTPException):
            gateway.evaluate_job(db, job.id, request, "qwen", "unit-test", mode)
        assert not calls and not db.exec(select(UsageReservation)).all()
        return
    result = gateway.evaluate_job(db, job.id, request, "qwen", "unit-test", mode)
    assert result["ocr_contract"] == "raw-v2"
    if mutation == "packing":
        saved = db.get(Job, job.id).payload["_evaluation_result"]
        assert saved["prediction"]["status"] == "succeeded"
        assert saved["unit_links"] == result["unit_links"] and len(saved["unit_links"]) == 2
        assert len(normalizations) == 13
    else:
        assert normalizations == [("document_number", "INV-001", None)]
        assert result["prediction"]["status"] == "needs_review"
        assert result["prediction"]["fields"] == {}
    assert db.exec(select(UsageReservation)).one().status == "settled"
    assert db.get(Job, job.id).payload["_evaluation_result"]["ocr_contract"] == "raw-v2"
    assert not settings.MODEL_SELECTION_VERIFIED
    with pytest.raises(HTTPException):
        gateway.evaluate_job(db, job.id, request, "qwen", "unit-test", mode)
    assert calls == [1]

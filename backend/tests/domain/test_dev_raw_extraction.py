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


@pytest.mark.parametrize(("amount_unit", "raw_v2", "expected_unit", "review"), [
    ("USD", True, None, []),
    ("CNY", True, "CNY", ["total_amount", "details/item/line_amount", "details/item/unit_price"]),
    (None, True, None, []),
    ("USD", False, "USD", []),
])
def test_raw_amount_currency_uses_evidenced_header(amount_unit, raw_v2, expected_unit, review):
    doc = SimpleNamespace(id=uuid4(), document_type="invoice", version=1)
    ocr, payload = sample("12", amount_unit, "total_amount")
    ocr["pages"][0]["tokens"].append({"id": "currency", "text": "USD", "bbox": [14, 0, 27, 12]})
    payload["fields"]["currency"] = {"raw_value": "USD", "unit": None,
                                     "evidence": {"kind": "tokens", "page": 1, "token_ids": ["currency"]}}
    amount = payload["fields"]["total_amount"]
    ocr["pages"][0]["tokens"].append({"id": "sku", "text": "ITEM-1", "bbox": [30, 0, 50, 12]})
    sku = {"raw_value": "ITEM-1", "unit": None, "evidence": {"kind": "tokens", "page": 1, "token_ids": ["sku"]}}
    payload["details"] = [{"id": "item", "fields": {"sku": sku, "line_amount": dict(amount), "unit_price": dict(amount)}}]
    if not raw_v2:
        for fields in [payload["fields"], payload["details"][0]["fields"]]:
            for field in fields.values():
                field["normalized_value"] = field["raw_value"]
    result = gateway.validated_structure(json.dumps(payload), doc, ocr, raw_v2=raw_v2)
    assert set(result["needs_review"]) == set(review)
    assert result["fields"]["currency"]["raw_value"] == "USD"
    details = result["details"][0]["fields"]
    for field in (result["fields"]["total_amount"], details["line_amount"], details["unit_price"]):
        assert field["unit"] == expected_unit and field["raw_value"] == field["normalized_value"] == "12"
        assert field["evidence"]["kind"] == ("unknown" if review else "tokens")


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
    read("hsku", "商品编码 SKU", 50, 10)
    fields["sku"] = read("sku", "A", 50, 20)
    cells.extend([{"bbox": [50, 10, 60, 20], "text": "商品编码 SKU"}, {"bbox": [50, 20, 60, 30], "text": "A"}])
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


@pytest.mark.parametrize("ambiguous", [False, True])
def test_raw_bill_of_lading_cartons_need_unique_label(packing_grid, ambiguous):
    page, data = packing_grid
    if ambiguous:
        page["tokens"].append({"id": "another-count", "text": "3", "bbox": [30, 1, 38, 8]})
    doc = SimpleNamespace(id=uuid4(), document_type="bill_of_lading", version=1)
    result = gateway.validated_structure(json.dumps({
        "fields": {"package_count": data["fields"]["package_count"]}, "details": []
    }), doc, {"pages": [page]}, raw_v2=True)
    count = result["fields"]["package_count"]
    assert count["raw_value"] == "3" and count["evidence"]["token_ids"] == ["count"]
    assert count["unit"] == (None if ambiguous else "carton")
    assert result["unit_links"] == ([] if ambiguous else [
        {"page": 1, "value_token": "count", "unit_token": "label"}])


@pytest.mark.parametrize("document_type", ["invoice", "customs_declaration"])
@pytest.mark.parametrize("layout", ["same_row", "other_row", "straddles", "other_page", "explicit"])
def test_raw_missing_quantity_unit_needs_verified_same_row(packing_grid, layout, document_type):
    page, data = packing_grid
    fields = data["details"][0]["fields"]
    quantity = fields["quantity"]
    quantity["unit"] = "carton" if layout == "explicit" else None
    pages = [page]
    if layout == "other_row":
        fields["unit"]["evidence"]["token_ids"] = ["other"]
    elif layout == "straddles":
        next(t for t in page["tokens"] if t["id"] == "unit")["bbox"] = [8, 21, 19, 29]
    elif layout == "other_page":
        fields["unit"]["evidence"]["page"] = 2
        pages.append({"page": 2, "tokens": [{"id": "unit", "text": fields["unit"]["raw_value"],
                                              "bbox": [11, 21, 18, 28]}], "tables": []})
    doc = SimpleNamespace(id=uuid4(), document_type=document_type, version=1)
    payload = {"fields": {}, "details": [{"id": "item", "fields": {
        k: fields[k] for k in ("sku", "description", "quantity", "unit")
    }}]}
    result = gateway.validated_structure(json.dumps(payload), doc, {"pages": pages}, raw_v2=True)
    recovered = result["details"][0]["fields"]["quantity"]
    assert recovered["raw_value"] == "12" and recovered["evidence"]["token_ids"] == ["quantity"]
    expected = {"same_row": "pcs", "explicit": "carton"}.get(layout)
    assert recovered["unit"] == expected
    assert result["unit_links"] == ([{"page": 1, "value_token": "quantity", "unit_token": "unit"}]
                                     if layout == "same_row" else [])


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


@pytest.mark.parametrize(("count_box", "explicit_unit", "accepted"), [
    ([2, 6, 10, 9], None, True),
    ([2, 6, 10, 9], "carton", True),
    ([30, 6, 38, 9], None, False),  # No horizontal overlap.
    ([2, 0, 10, 1], None, False),  # Number is above the label.
    ([2, 3, 10, 8], None, False),  # Boxes overlap vertically.
    ([10, 6, 45, 9], "carton", False),  # Number straddles a neighboring cell.
])
def test_stacked_carton_count_requires_same_cell(packing_grid, count_box, explicit_unit, accepted):
    page, data = packing_grid
    page["tokens"][0]["bbox"] = [2, 1, 25, 4]
    page["tokens"][1]["bbox"] = count_box
    page["tables"][0]["cells"].append({"bbox": [41, 0, 49, 10], "text": "Other"})
    data["fields"]["package_count"]["unit"] = explicit_unit
    result = gateway.validated_structure(json.dumps(data), DOC, {"pages": [page]}, raw_v2=True)
    links = [link for link in result["unit_links"] if link["value_token"] == "count"]
    if accepted:
        count = result["fields"]["package_count"]
        assert count["raw_value"] == "3" and count["unit"] == "carton"
        assert count["evidence"]["token_ids"] == ["count"]
        assert result["needs_review"] == []
        assert links == [{"page": 1, "value_token": "count", "unit_token": "label"}]
    else:
        assert result["needs_review"] == ["package_count"]
        assert links == []


def test_unrelated_table_does_not_change_explicit_units(packing_grid):
    page, data = packing_grid
    page["tables"][0]["token_ids"] = ["other"]
    data["fields"]["package_count"]["unit"] = "箱"
    data["details"][0]["fields"]["packing_quantity"]["unit"] = "件"
    result = gateway.validated_structure(json.dumps(data), DOC, {"pages": [page]}, raw_v2=True)
    assert result["prediction"]["status"] == "succeeded" and result["unit_links"] == []
    assert result["fields"]["package_count"]["unit"] == "箱"
    assert result["details"][0]["fields"]["packing_quantity"]["unit"] == "件"


@pytest.mark.parametrize("layout", ["footer", "unrelated_table", "same_cell"])
def test_explicit_carton_count_with_evidence_on_another_page(packing_grid, layout):
    page, data = packing_grid
    next_page = {"page": 2, "tokens": [{"id": "page2-count", "text": "3", "bbox": [21, 1, 28, 8]}], "tables": []}
    if layout == "unrelated_table":
        page["tokens"][0]["text"] = "Other label"
    elif layout == "same_cell":
        label = {**page["tokens"][0], "id": "page2-label"}
        next_page["tokens"].append(label)
        next_page["tables"].append({"token_ids": ["page2-label", "page2-count"],
                                    "cells": [page["tables"][0]["cells"][0]]})
    count = data["fields"]["package_count"]
    count["unit"] = "carton"
    count["evidence"] = {"kind": "tokens", "page": 2, "token_ids": ["page2-count"]}
    result = gateway.validated_structure(json.dumps(data), DOC, {"pages": [page, next_page]}, raw_v2=True)
    recovered = result["fields"]["package_count"]
    links = [link for link in result["unit_links"] if link["value_token"] == "page2-count"]
    assert recovered["raw_value"] == "3" and recovered["unit"] == "carton"
    if layout == "footer":
        assert result["needs_review"] == ["package_count"]
        assert recovered["evidence"]["kind"] == "unknown"
        assert result["prediction"]["status"] == "needs_review"
        assert links == []
    else:
        assert result["needs_review"] == []
        assert recovered["evidence"] == count["evidence"]
        assert result["prediction"]["status"] == "succeeded"
        assert links == ([{"page": 2, "value_token": "page2-count", "unit_token": "page2-label"}]
                         if layout == "same_cell" else [])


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
        next(c for c in table["cells"] if c["text"] == "装箱数 Packed")["text"] = "毛重 kg"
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


@pytest.mark.parametrize("case", ["outside_conflict", "outside_matching", "external_count", "shift_group",
                                   "sku", "package_number", "straddles", "width_conflict", "other_page"])
def test_unit_links_need_whole_cells_and_matching_trade_row(packing_grid, case):
    page, data = packing_grid
    table = page["tables"][0]
    fields = data["details"][0]["fields"]
    packed = fields["packing_quantity"]
    pages = [page]
    if case == "other_page":
        packed["unit"] = "箱"
        pages.append({"page": 2, "tokens": [{"id": "footer", "text": "12", "bbox": [0, 0, 10, 10]}], "tables": []})
        packed["evidence"] = {"kind": "tokens", "page": 2, "token_ids": ["footer"]}
    elif case in {"outside_conflict", "outside_matching", "external_count"}:
        field = data["fields"]["package_count"] if case == "external_count" else packed
        field["unit"] = "箱" if case == "outside_conflict" else "pcs"
        page["tokens"].append({"id": "footer", "text": field["raw_value"], "bbox": [1, 60, 8, 68]})
        field["evidence"]["token_ids"] = ["footer"]
    elif case == "straddles":
        next(t for t in page["tokens"] if t["id"] == "unit")["bbox"] = [8, 21, 19, 29]
    elif case == "width_conflict":
        page["tokens"].append({"id": "wide", "text": "ｃａｒｔｏｎ", "bbox": [41, 21, 49, 29]})
        table["token_ids"].append("wide")
        table["cells"].append({"text": "ｃａｒｔｏｎ", "bbox": [40, 20, 50, 30]})
    else:
        moved = {"quantity", "unit", "packing_quantity"} if case == "shift_group" else {case}
        for name, x in [("sku", 50), ("quantity", 0), ("package_number", 20), ("packing_quantity", 30)]:
            text = fields[name]["raw_value"]
            page["tokens"].append({"id": name + "2", "text": text, "bbox": [x + 1, 31, x + 8, 38]})
            table["token_ids"].append(name + "2")
            table["cells"].append({"bbox": [x, 30, x + 10, 40], "text": text})
        for name in moved:
            fields[name]["evidence"]["token_ids"] = ["other" if name == "unit" else name + "2"]
    result = gateway.validated_structure(json.dumps(data), DOC, {"pages": pages}, raw_v2=True)
    path = "package_count" if case == "external_count" else "details/item/packing_quantity"
    assert result["needs_review"] == [path] and len(result["unit_links"]) == 1
    assert result["prediction"]["status"] == "needs_review" and not result["prediction"]["fields"]
    assert result["details"][0]["fields"]["packing_quantity"]["unit"] == (
        "pcs" if case == "external_count" else packed["unit"]
    )


def test_raw_plan_scoped_to_explicit_frozen_dataset():
    from eval.compare import extraction_contract

    plan = {"dataset": "development", "selected": "qwen", "ocr_contract": "raw-v2"}
    assert extraction_contract(plan) == "raw-v2"
    assert extraction_contract(plan | {"dataset": "acceptance"}) == "raw-v2"
    assert extraction_contract({}) is None
    for override in ({"dataset": "other"}, {"dataset": None}, {"selected": None}, {"ocr_contract": "unknown"}):
        with pytest.raises(ValueError):
            extraction_contract(plan | override)


@pytest.mark.parametrize("mutation", ["ok", "packing", "acceptance", "cross_split", "wrong_hash", "wrong_split", "tools", "wrong_contract"])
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
    dataset = "acceptance" if mutation in {"acceptance", "cross_split"} else "development"
    manifest = {"version": 2, "split": dataset, "files": [
        {"sha256": "1" * 64 if mutation == "wrong_hash" else doc.sha256,
         "document_type": doc.document_type, "format": "png"}]}
    data = json.dumps(manifest).encode()
    dev = tmp_path / "samples" / dataset
    dev.mkdir(parents=True)
    (dev / "manifest.json").write_bytes(data)
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval/manifest.json").write_text(json.dumps({
        "sets": {dataset: {"manifest_sha256": hashlib.sha256(data).hexdigest()}}}))
    if mutation == "cross_split":
        other = tmp_path / "samples/development"
        other.mkdir()
        unrelated = json.dumps({**manifest, "split": "development", "files": []}).encode()
        (other / "manifest.json").write_bytes(unrelated)
        (tmp_path / "eval/manifest.json").write_text(json.dumps({"sets": {
            dataset: {"manifest_sha256": hashlib.sha256(data).hexdigest()},
            "development": {"manifest_sha256": hashlib.sha256(unrelated).hexdigest()},
        }}))
    monkeypatch.setattr(files, "FROZEN_ROOT", tmp_path)
    mode = "tools" if mutation == "tools" else "extract"
    binding = {"provider": "qwen", "run_id": "unit-test", "mode": mode,
               "dataset": "other" if mutation == "wrong_split" else "development" if mutation == "cross_split" else dataset,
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
    if mutation not in {"ok", "packing", "acceptance"}:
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

def test_dev_observer_explains_raw_evidence_without_leaking_source(packing_grid):
    from eval.dev_diagnostics import observe_dev_extract

    page, data = packing_grid
    fields = data["details"][0]["fields"]
    data["details"][0]["id"] = "secret/customer SKU"
    fields["description"]["evidence"]["token_ids"].append("secret-invented-reference")
    fields["package_number"]["evidence"] = {"kind": "unknown", "reason": "secret-model-reason"}
    page["tokens"].append({"id": "t99", "text": "secret-source-text", "bbox": [52, 22, 64, 27]})
    fields["sku"].update(raw_value="secret-source-text", evidence={"kind": "tokens", "page": 1, "token_ids": ["t99"]})
    ocr = {"pages": [page]}
    content = json.dumps(data)
    expected = gateway.validated_structure(content, DOC, ocr, raw_v2=True)
    with observe_dev_extract({"dataset": "development"}, gateway, normalizer=normalization) as facts:
        result = gateway.validated_structure(content, DOC, ocr, raw_v2=True)
    assert result == expected
    rows = {item["path"]: item for item in facts["fields"]}
    assert rows["details/1/description"]["status"] == "unresolvable_token"
    assert rows["details/1/description"]["unknown_references"] == 1
    assert rows["details/1/package_number"]["status"] == "model_marked_unknown"
    assert rows["details/1/packing_quantity"]["status"] == "unresolved_packing_unit"
    assert rows["details/1/sku"]["references"] == [
        {"token": "t99", "cells": [[1, 3, 5]]}
    ]
    assert "secret" not in repr(facts)
    assert result["prediction"]["status"] == "needs_review"



@pytest.mark.parametrize("case", ["wrong_row", "same_value_wrong_row", "wrong_column", "two_candidates",
                                  "incorrect_value", "missing_source"])
def test_raw_packed_reference_repair_requires_unique_verified_row(packing_grid, case):
    page, data = packing_grid
    table = page["tables"][0]
    packed = data["details"][0]["fields"]["packing_quantity"]
    other_value = "12" if case == "same_value_wrong_row" else "18"
    table["cells"].append({"bbox": [30, 30, 40, 40], "text": other_value})
    page["tokens"].append({"id": "other-packed", "text": other_value, "bbox": [31, 31, 38, 38]})
    table["token_ids"].append("other-packed")
    packed["evidence"]["token_ids"] = [{"wrong_column": "quantity", "missing_source": "missing"}
                                      .get(case, "other-packed")]
    if case == "two_candidates":
        page["tokens"].append({"id": "extra-packed", "text": "12", "bbox": [33, 21, 38, 28]})
        table["token_ids"].append("extra-packed")
    if case == "incorrect_value":
        packed["raw_value"] = "99"

    from eval.dev_diagnostics import observe_dev_extract

    with observe_dev_extract({"dataset": "development"}, gateway) as diagnostic:
        result = gateway.validated_structure(json.dumps(data), DOC, {"pages": [page]}, raw_v2=True)
    restored = result["details"][0]["fields"]["packing_quantity"]
    if case in {"wrong_row", "same_value_wrong_row"}:
        assert result["needs_review"] == []
        assert restored["raw_value"] == "12"
        assert restored["evidence"]["token_ids"] == ["packing_quantity"]
        assert restored["unit"] == "pcs"
        status = {field["path"]: field["status"] for field in diagnostic["fields"]}
        assert status["details/1/packing_quantity"] == "citation_repaired"
    else:
        assert result["needs_review"] == ["details/item/packing_quantity"]
        assert restored["evidence"]["kind"] == "unknown"


@pytest.mark.parametrize("case", ["missing", "conflict", "off_row"])
def test_raw_packed_quantity_unit_comes_from_verified_same_row(packing_grid, case):
    page, data = packing_grid
    fields = data["details"][0]["fields"]
    fields["quantity"]["unit"] = "carton" if case == "conflict" else None
    if case == "off_row":
        fields["unit"]["evidence"]["token_ids"] = ["other"]

    result = gateway.validated_structure(json.dumps(data), DOC, {"pages": [page]}, raw_v2=True)
    output = result["details"][0]["fields"]
    if case == "missing":
        assert not result["needs_review"]
        assert output["quantity"]["unit"] == output["packing_quantity"]["unit"] == "pcs"
        assert {"page": 1, "value_token": "quantity", "unit_token": "unit"} in result["unit_links"]
    else:
        assert result["needs_review"] == ["details/item/packing_quantity"]
        assert output["quantity"]["unit"] == fields["quantity"]["unit"]


def test_raw_packing_prompt_requires_evidence_from_the_packed_column_and_same_row(packing_grid):
    page, _ = packing_grid
    ocr = {"schema_version": 1, "pages": [page]}
    prompt = gateway.build_request(ocr, "packing_list", raw_v2=True)["messages"][0]["content"]
    assert "Packed column on the same row" in prompt
    assert "Use the Unit column on that row" in prompt
    assert "Packed column on the same row" not in gateway.build_request(ocr, "packing_list")["messages"][0]["content"]



@pytest.mark.parametrize("obstruction", [None, "overlapping_token", "missing_cell", "extra_column", "unexpected_unit"])
def test_complete_packing_grid_reads_details_without_model_values(packing_grid, obstruction):
    from eval.dev_diagnostics import observe_dev_extract

    page, data = packing_grid
    table = page["tables"][0]
    page["tokens"] = [token for token in page["tokens"] if token["id"] != "other"]
    table["token_ids"].remove("other")
    table["cells"] = [cell for cell in table["cells"] if cell["bbox"][1] != 30]
    table["cells"].extend([
        {"bbox": [60, 10, 70, 20], "text": "品名 Description"},
        {"bbox": [60, 20, 70, 30], "text": "Item"},
    ])
    if obstruction == "overlapping_token":
        page["tokens"].append({"id": "straddle", "text": "other", "bbox": [59, 21, 62, 26]})
    elif obstruction == "missing_cell":
        table["cells"].pop()
    elif obstruction == "extra_column":
        table["cells"].append({"bbox": [70, 10, 80, 20], "text": "Weight"})
    elif obstruction == "unexpected_unit":
        next(token for token in page["tokens"] if token["id"] == "unit")["text"] = "bags"
    ocr = {"schema_version": 1, "pages": [page]}
    prompt = gateway.build_request(ocr, "packing_list", raw_v2=True)["messages"][0]["content"]
    with observe_dev_extract({"dataset": "development"}, gateway) as diagnostic:
        result = gateway.validated_structure(json.dumps({
            "fields": data["fields"], "details": [] if obstruction else ["unusable model detail"],
        }), DOC, ocr, raw_v2=True)
    if obstruction:
        assert "empty details array" not in prompt
        assert result["missing_required"] == ["details"]
        return
    assert "empty details array" in prompt
    assert result["ocr_detail_rows"] == 1 and result["prediction"]["status"] == "succeeded"
    packed = result["details"][0]["fields"]["packing_quantity"]
    assert packed["raw_value"] == "12" and packed["unit"] == "pcs"
    assert packed["evidence"]["token_ids"] == ["packing_quantity"]
    assert sum(field["status"] == "ocr_table_verified" for field in diagnostic["fields"]) == 6


@pytest.mark.parametrize("ambiguous", [False, True])
def test_packing_header_replaces_cell_citations_only_with_complete_ocr(packing_grid, ambiguous):
    from eval.dev_diagnostics import observe_dev_extract

    page, data = packing_grid
    table = page["tables"][0]
    table["cells"] = [cell for cell in table["cells"] if cell["bbox"][1] not in (0, 30)]
    table["cells"].extend([
        {"bbox": [60, 10, 70, 20], "text": "品名 Description"},
        {"bbox": [60, 20, 70, 30], "text": "Item"},
    ])
    fields = data["fields"]
    labels = dict(zip(fields, (
        "箱数 Cartons", "单号 Document No", "日期 Date", "发货人 Shipper",
        "收货人 Consignee", "毛重 Gross g", "净重 Net kg",
    ), strict=True))
    header = {"cells": [], "token_ids": []}
    table["token_ids"].remove("label")
    page["tokens"] = [token for token in page["tokens"] if token["id"] != "label"]
    for number, (name, source) in enumerate(fields.items()):
        ref, = source["evidence"]["token_ids"]
        table["token_ids"].remove(ref)
        token = next(token for token in page["tokens"] if token["id"] == ref)
        top = 40 + number * 10
        token["bbox"] = [22, top + 1, 33, top + 8]
        label_id = f"label-{name}"
        page["tokens"].append({"id": label_id, "text": labels[name], "bbox": [2, top + 1, 15, top + 8]})
        header["token_ids"].extend([label_id, ref])
        header["cells"].append({"bbox": [0, top, 44, top + 10], "text": f"{labels[name]} {token['text']}"})
        source["evidence"] = {"kind": "cell", "sheet": "model", "cell": f"A{number + 1}"}
    if ambiguous:
        page["tokens"].append({"id": "extra", "text": "8", "bbox": [35, 41, 43, 48]})
        header["token_ids"].append("extra")
    page["tables"].append(header)

    with observe_dev_extract({"dataset": "development"}, gateway) as diagnostic:
        result = gateway.validated_structure(json.dumps({"fields": fields, "details": []}), DOC,
                                             {"pages": [page]}, raw_v2=True)
    assert result["ocr_detail_rows"] == 1
    if ambiguous:
        assert not result["ocr_header_fields"] and result["needs_review"]
    else:
        assert result["ocr_header_fields"] == sorted(fields) and not result["needs_review"]
        assert result["fields"]["gross_weight"]["normalized_value"] == "1.5"
        assert result["fields"]["gross_weight"]["evidence"]["token_ids"] == ["gross"]
        assert sum(row["status"] == "ocr_header_verified" for row in diagnostic["fields"]) == 7


def test_invoice_price_citation_requires_ocr_text_match():
    doc = SimpleNamespace(id=uuid4(), document_type="invoice", version=1)
    ocr, data = sample("13", None, "unit_price")
    data["details"] = [{"id": "item", "fields": data["fields"]}]
    data["fields"] = {}
    result = gateway.validated_structure(json.dumps(data), doc, ocr, raw_v2=True)
    assert result["details"][0]["fields"]["unit_price"]["evidence"]["token_ids"] == ["t1"]
    ocr["pages"][0]["tokens"][0]["text"] = "113"
    result = gateway.validated_structure(json.dumps(data), doc, ocr, raw_v2=True)
    assert result["details"][0]["fields"]["unit_price"]["evidence"]["kind"] == "unknown"

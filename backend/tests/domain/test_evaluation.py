import copy
import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from eval.score import score, verify_manifest
from pydantic import ValidationError

from app.domain.documents.normalization import (
    comparable_amounts,
    convert_quantity,
    normalize_value,
)
from app.domain.documents.schemas import ExtractionRevisionView

ROOT = Path(__file__).resolve().parents[3]


def example():
    gold = [{"id": "a", "document_type": "invoice", "format": "pdf",
             "fields": {"document_number": {"value": "INV-1"}, "date": {"value": "2026-12-10"}},
             "details": [{"sku": "A", "fields": {"quantity": {"value": "2"}, "unit_price": {"value": "3"}}}],
             "required": ["document_number", "date", "details/A/quantity"], "differences": ["arithmetic"], "negative": False}]
    predictions = [{"id": "a", "origin": "automatic", "status": "succeeded",
                    "fields": copy.deepcopy(gold[0]["fields"]), "details": copy.deepcopy(gold[0]["details"]),
                    "findings": [{"rule": "arithmetic", "status": "difference"}]}]
    return gold, predictions


def test_missing_extra_and_duplicate_details_count_as_errors():
    gold, predictions = example()
    perfect = score(predictions, gold)
    assert (perfect["correct"], perfect["denominator"], perfect["accuracy"]) == (5, 5, 1)
    assert perfect["required_coverage"] == {"covered": 3, "denominator": 3, "coverage": 1}
    assert perfect["by_type"]["invoice"]["accuracy"] == 1
    assert perfect["by_format"]["pdf"]["accuracy"] == 1
    assert perfect["details"]["denominator"] == 3
    for mutation, expected in [("missing", (4, 5)), ("wrong", (4, 5)), ("extra", (5, 6)), ("duplicate", (5, 8)), ("extra_field", (5, 6))]:
        p = copy.deepcopy(predictions)
        if mutation == "missing":
            del p[0]["fields"]["date"]
        elif mutation == "wrong":
            p[0]["details"][0]["fields"]["quantity"]["value"] = "9"
        elif mutation == "extra":
            p[0]["details"].append({"sku": "B", "fields": {}})
        elif mutation == "duplicate":
            p[0]["details"].append(copy.deepcopy(p[0]["details"][0]))
        else:
            p[0]["fields"]["unwanted"] = {"value": "0"}
        result = score(p, gold)
        assert (result["correct"], result["denominator"]) == expected
        assert result["accuracy"] < 1 and result["errors"]


def test_manual_missing_review_negative_and_false_positives():
    gold, predictions = example()
    predictions[0]["origin"] = "manual"
    result = score(predictions, gold)
    assert result["accuracy"] == 0 and result["excluded_manual"] == ["a"]
    predictions[0]["origin"] = "automatic"
    predictions[0]["findings"][0]["status"] = "needs_review"
    assert score(predictions, gold)["differences"]["hits"] == 0
    gold[0]["differences"] = []
    predictions[0]["findings"][0]["status"] = "difference"
    assert score(predictions, gold)["differences"]["false_positives"] == 1
    gold[0]["negative"] = True
    predictions[0]["status"] = "needs_review"
    predictions[0]["fields"] = {}
    predictions[0]["details"] = []
    result = score(predictions, gold)
    assert result["denominator"] == 0 and result["accuracy"] is None
    assert result["negative"] == {"correct": 1, "denominator": 1}
    assert score([], example()[0])["accuracy"] == 0


@pytest.mark.parametrize("mutation", ["unknown", "duplicate", "invalid_status", "invalid_origin", "extra_top", "bad_value", "bad_fields", "duplicate_finding"])
def test_invalid_predictions_rejected(mutation):
    gold, p = example()
    if mutation == "unknown":
        p[0]["id"] = "unknown"
    elif mutation == "duplicate":
        p.append(copy.deepcopy(p[0]))
    elif mutation == "invalid_status":
        p[0]["status"] = "whatever"
    elif mutation == "invalid_origin":
        p[0]["origin"] = "human-ish"
    elif mutation == "extra_top":
        p[0]["extra"] = 1
    elif mutation == "bad_value":
        p[0]["fields"]["date"] = {"value": None}
    elif mutation == "bad_fields":
        p[0]["fields"] = []
    else:
        p[0]["findings"] *= 2
    with pytest.raises(ValueError):
        score(p, gold)


@pytest.mark.parametrize("field,value,unit,want", [
    ("date", "2026/12/10", None, "2026-12-10"),
    ("date", "2026年12月10日", None, "2026-12-10"),
    ("description", "  合成\u3000  goods \n A ", None, "合成 goods A"),
    ("quantity", "02.500", "pcs", "2.5"),
    ("gross_weight", "2500", "g", "2.5"),
    ("length", "120", "mm", "12"),
    ("length", "1.2", "m", "120"),
    ("total_amount", "001.2300", None, "1.23"),
])
def test_normalization(field, value, unit, want):
    assert normalize_value(field, value, unit) == want


@pytest.mark.parametrize("field,value,unit", [("quantity", "", None), ("quantity", "NaN", None), ("date", "01/02/26", None), ("gross_weight", "2", "lb"), ("length", "2", None)])
def test_normalization_refuses_guessing(field, value, unit):
    with pytest.raises(ValueError):
        normalize_value(field, value, unit)


def test_units_and_trade_basis_are_not_guessed():
    assert convert_quantity("2", "箱", "pcs", "12") == "24"
    assert convert_quantity("24", "件", "carton", "12") == "2"
    with pytest.raises(ValueError):
        convert_quantity("2", "carton", "pcs", None)
    assert comparable_amounts("USD", "USD", "FOB", "FOB")
    assert not comparable_amounts("USD", "CNY", "FOB", "FOB")
    assert not comparable_amounts("USD", "USD", None, "FOB")


def test_extraction_evidence_resolves_real_tokens_and_cells():
    data = {"id": str(uuid4()), "document_id": str(uuid4()), "document_type": "invoice", "document_version": 1,
            "version": 1, "modified_by": None, "origin": "automatic", "fields": {
                "document_number": {"raw_value": "INV-1", "normalized_value": "INV-1", "unit": None,
                                    "evidence": {"kind": "tokens", "page": 1, "token_ids": ["t1"]}, "confidence": None}}, "details": []}
    revision = ExtractionRevisionView.model_validate(data)
    revision.validate_sources({"pages": [{"page": 1, "tokens": [{"id": "t1", "text": "INV-1", "bbox": [1, 2, 3, 4]}]}]}, {})
    with pytest.raises(ValueError):
        revision.validate_sources({"pages": []}, {})
    with pytest.raises(ValueError):
        revision.validate_sources({"pages": [{"page": 1, "tokens": [{"id": "t1", "text": "OTHER", "bbox": [1, 2, 3, 4]}]}]}, {})
    field = data["fields"]["document_number"]
    field["evidence"] = {"kind": "cell", "sheet": "单证", "cell": "B2"}
    ExtractionRevisionView.model_validate(data).validate_sources(None, {"单证!B2": "INV-1"})
    field["evidence"] = {"kind": "unknown", "reason": "source unavailable"}
    assert ExtractionRevisionView.model_validate(data).review_fields() == ["document_number"]
    field["confidence"] = 0.99
    with pytest.raises(ValidationError):
        ExtractionRevisionView.model_validate(data)


def test_frozen_manifests_complete_independent_and_tamper_rejected(tmp_path):
    sets = [verify_manifest(ROOT / "samples" / split / "manifest.json") for split in ("development", "acceptance")]
    assert [len(s) for s in sets] == [28, 28]
    assert {s["id"] for s in sets[0]}.isdisjoint(s["id"] for s in sets[1])
    for split in ("development", "acceptance"):
        records = sets[0 if split == "development" else 1]
        assert sum(r["format"] == "xlsx" for r in records) == 4
        assert len({(r["document_type"], r["layout"], r["format"]) for r in records if r["format"] != "xlsx"}) == 24
    hashes = [json.loads((ROOT / "samples" / s / "manifest.json").read_text())["files"] for s in ("development", "acceptance")]
    assert {r["sha256"] for r in hashes[0]}.isdisjoint(r["sha256"] for r in hashes[1])
    assert len(verify_manifest(ROOT / "samples/negative/manifest.json")) >= 2
    manifest = tmp_path / "manifest.json"
    manifest.write_text((ROOT / "samples/acceptance/manifest.json").read_text() + " ")
    with pytest.raises(ValueError):
        verify_manifest(manifest)


def test_cli_exit_codes(tmp_path):
    gold, p = example()
    g, pred, out = [tmp_path / name for name in ("gold.json", "pred.json", "out.json")]
    g.write_text(json.dumps(gold))
    pred.write_text(json.dumps(p))
    command = [sys.executable, str(ROOT / "eval/score.py"), "--predictions", str(pred), "--gold", str(g), "--output", str(out)]
    assert subprocess.run(command, capture_output=True).returncode == 0
    pred.write_text("[]")
    assert subprocess.run(command, capture_output=True).returncode == 1
    pred.write_text("{}")
    assert subprocess.run(command, capture_output=True).returncode == 2
    assert json.loads(out.read_text())["status"] == "invalid_input"


def test_duplicate_sku_cannot_hide_behind_reserved_path_and_invalid_gold():
    gold, p = example()
    p[0]["details"][0]["sku"] = "A/quantity"
    with pytest.raises(ValueError):
        score(p, gold)


def test_source_and_baseline_hashes_are_verified(tmp_path):
    import shutil

    folder = tmp_path / "acceptance"
    shutil.copytree(ROOT / "samples/acceptance", folder)
    assert len(verify_manifest(folder / "manifest.json")) == 28
    (folder / "task-baselines.json").write_text("[]")
    with pytest.raises(ValueError):
        verify_manifest(folder / "manifest.json")


def test_normalized_score_respects_units_and_missing_documents():
    gold, p = example()
    p[0]["fields"]["date"]["value"] = "2026/12/10"
    p[0]["details"][0]["fields"]["quantity"] = {"value": "02.00", "unit": "件"}
    gold[0]["details"][0]["fields"]["quantity"]["unit"] = "pcs"
    assert score(p, gold)["accuracy"] == 1
    p[0]["details"][0]["fields"]["quantity"]["unit"] = "carton"
    assert score(p, gold)["accuracy"] == .8
    assert score([], gold)["required_coverage"]["coverage"] == 0


def test_applicability_and_missing_values_are_explicit():
    from app.domain.documents.schemas import FIELD_PROFILES

    assert "total_amount" not in FIELD_PROFILES["packing_list"]["required"] | FIELD_PROFILES["packing_list"]["optional"]
    assert "unit_price" not in FIELD_PROFILES["bill_of_lading"]["required"]
    data = {"id": str(uuid4()), "document_id": str(uuid4()), "document_type": "packing_list", "document_version": 1,
            "version": 1, "modified_by": None, "origin": "automatic", "fields": {}, "details": []}
    revision = ExtractionRevisionView.model_validate(data)
    assert "gross_weight" in revision.missing_required() and "details" in revision.missing_required()
    data["fields"]["total_amount"] = {"raw_value": "1", "normalized_value": "1", "unit": None, "evidence": {"kind": "unknown", "reason": "not available"}}
    with pytest.raises(ValidationError):
        ExtractionRevisionView.model_validate(data)


def test_all_frozen_inputs_match_independent_gold_and_real_formats():
    from decimal import Decimal

    from openpyxl import load_workbook
    from PIL import Image
    from pypdf import PdfReader

    signatures = []
    for split in ("development", "acceptance"):
        folder = ROOT / "samples" / split
        sources = json.loads((folder / "source-originals.json").read_text(encoding="utf-8"))
        gold = json.loads((folder / "gold.json").read_text(encoding="utf-8"))
        signatures.append({json.dumps({"headers": s["headers"], "rows": s["rows"]}, sort_keys=True) for s in sources})
        assert len(signatures[-1]) == 28
        for source, answer in zip(sources, gold, strict=True):
            assert source["id"] == answer["id"]
            for key, value in source["headers"].items():
                assert value.replace("/", "-") == answer["fields"][key]["value"]
            for row, detail in zip(source["rows"], answer["details"], strict=True):
                assert row["sku"] == detail["sku"]
                for key, value in row.items():
                    if key != "sku":
                        assert value == detail["fields"][key]["value"]
            if source["document_type"] == "invoice":
                total = sum(Decimal(row["quantity"]) * Decimal(row["unit_price"]) for row in source["rows"])
                assert Decimal(source["headers"]["total_amount"]) - total == (1 if answer["differences"] else 0)
            path = folder / "files" / f"{source['id']}.{source['format']}"
            if source["format"] == "xlsx":
                workbook = load_workbook(path)
                sheet = workbook["单证"]
                assert sheet["D10"].value == source["rows"][0]["quantity"]
                assert not workbook._external_links
                assert all(cell.data_type != "f" for row in sheet for cell in row)
            elif source["format"] == "pdf":
                assert len(PdfReader(path).pages) == 1
            else:
                with Image.open(path) as im:
                    im.verify()
    assert signatures[0].isdisjoint(signatures[1])


def test_unknown_basis_and_failed_predictions_cannot_claim_difference_hits():
    assert not comparable_amounts("USD", "USD", "unknown", "unknown")
    gold, p = example()
    p[0].update(status="failed", fields={}, details=[])
    assert score(p, gold)["differences"]["hits"] == 0

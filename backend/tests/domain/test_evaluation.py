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


@pytest.mark.parametrize("raw,want", [("件", "pcs"), ("pcs", "pcs"), ("箱", "carton"), ("carton", "carton")])
def test_standalone_unit_uses_quantity_aliases(raw, want):
    assert normalize_value("unit", raw, None) == want
    gold, p = example()
    gold[0]["details"][0]["fields"]["unit"] = {"value": want}
    p[0]["details"][0]["fields"]["unit"] = {"value": raw}
    assert score(p, gold)["accuracy"] == 1


def test_standalone_unit_refuses_unknown():
    with pytest.raises(ValueError):
        normalize_value("unit", "crate", None)


@pytest.mark.parametrize("currency,want", [("USD", True), ("CNY", True), ("ABC", False), ("XXX", False), ("UNK", False), ("usd", False), (None, False)])
def test_currency_comparison_uses_design_scope(currency, want):
    assert comparable_amounts(currency, currency, "FOB", "FOB") is want


def revision_from_gold(record):
    def fields(values):
        return {name: {"raw_value": value["value"], "normalized_value": value["value"],
                       "unit": value.get("unit"), "evidence": {"kind": "cell", "sheet": "test", "cell": "A1"}}
                for name, value in values.items()}

    return ExtractionRevisionView.model_validate({
        "id": str(uuid4()), "document_id": str(uuid4()), "document_type": record["document_type"],
        "document_version": 1, "version": 1, "modified_by": None, "origin": "automatic",
        "fields": fields(record["fields"]),
        "details": [{"id": str(i), "fields": fields({"sku": {"value": d["sku"]}, **d["fields"]})}
                    for i, d in enumerate(record["details"])]})


@pytest.mark.parametrize("split", ["development", "acceptance"])
def test_frozen_schema_export_and_required_denominator_agree(split):
    from app.domain.documents.schemas import FIELD_PROFILES

    gold = verify_manifest(ROOT / "samples" / split / "manifest.json")
    predictions = []
    for record in gold:
        revision = revision_from_gold(record)
        assert revision.missing_required() == []
        profile = FIELD_PROFILES[record["document_type"]]
        required = set(profile["required"])
        for detail in record["details"]:
            prefix = f"details/{detail['sku']}"
            required.update(prefix if name == "sku" else f"{prefix}/{name}" for name in profile["detail_required"])
        assert set(record["required"]) == required
        predictions.append(revision.to_evaluation(record["id"], [{"rule": rule, "status": "difference"} for rule in record["differences"]]))
    result = score(predictions, gold)
    assert result["accuracy"] == 1
    assert result["required_coverage"] == {"covered": sum(len(g["required"]) for g in gold),
                                           "denominator": sum(len(g["required"]) for g in gold), "coverage": 1}


def test_missing_sku_exports_needs_review_without_matching_by_row_id():
    gold, _ = example()
    revision = revision_from_gold(gold[0])
    del revision.details[0].fields["sku"]
    assert "details/0/sku" in revision.missing_required()
    p = revision.to_evaluation("a", [{"rule": "arithmetic", "status": "difference"}])
    assert p["status"] == "needs_review" and p["details"] == [] and p["fields"] == {}
    result = score([p], gold)
    assert result["accuracy"] == 0 and result["differences"]["hits"] == 0


@pytest.mark.parametrize("shape", ["empty", "description", "unknown_sku", "trusted_sku", "no_details"])
def test_bill_of_lading_optional_details_export_only_with_trusted_sku(shape):
    gold = next(r for r in verify_manifest(ROOT / "samples/development/manifest.json")
                if r["document_type"] == "bill_of_lading")
    data = revision_from_gold(gold).model_dump()
    field = {"raw_value": "Goods", "normalized_value": "Goods", "unit": None,
             "evidence": {"kind": "cell", "sheet": "test", "cell": "A1"}}
    fields = {} if shape == "empty" else {"description": field}
    if shape in {"unknown_sku", "trusted_sku"}:
        fields["sku"] = {**field, "raw_value": "A", "normalized_value": "A"}
        if shape == "unknown_sku":
            fields["sku"]["evidence"] = {"kind": "unknown", "reason": "code unconfirmed"}
    data["details"] = [] if shape == "no_details" else [{"id": "row-1", "fields": fields}]
    revision = ExtractionRevisionView.model_validate(data)
    assert revision.missing_required() == []
    needs_review = shape not in {"trusted_sku", "no_details"}
    prediction = revision.to_evaluation(gold["id"], [{"rule": "arithmetic", "status": "difference"}])
    assert revision.review_fields() == (["details/row-1/sku"] if needs_review else [])
    assert prediction["status"] == ("needs_review" if needs_review else "succeeded")
    if needs_review:
        assert prediction["fields"] == {} and prediction["details"] == []
        result = score([prediction], [gold])
        assert result["accuracy"] == 0 and result["required_coverage"]["covered"] == 0
        assert result["differences"]["hits"] == result["differences"]["false_positives"] == 0
    elif shape == "trusted_sku":
        assert prediction["details"] == [{"sku": "A", "fields": {"description": {"value": "Goods", "unit": None}}}]
        assert score([prediction], [gold])["details"]["denominator"] == 2
    else:
        assert prediction["details"] == []
        assert score([prediction], [gold])["accuracy"] == 1


@pytest.mark.parametrize("document_type", ["invoice", "packing_list", "customs_declaration"])
@pytest.mark.parametrize("shape", ["missing_sku", "unknown_sku", "no_details"])
def test_other_profiles_still_require_details_and_trusted_sku(document_type, shape):
    gold = next(r for r in verify_manifest(ROOT / "samples/development/manifest.json")
                if r["document_type"] == document_type)
    data = revision_from_gold(gold).model_dump()
    if shape == "no_details":
        data["details"] = []
    elif shape == "missing_sku":
        del data["details"][0]["fields"]["sku"]
    else:
        data["details"][0]["fields"]["sku"]["evidence"] = {"kind": "unknown", "reason": "code unconfirmed"}
    revision = ExtractionRevisionView.model_validate(data)
    if shape == "unknown_sku":
        assert revision.missing_required() == []
        assert "details/0/sku" in revision.review_fields()
    else:
        assert ("details" if shape == "no_details" else "details/0/sku") in revision.missing_required()
    prediction = revision.to_evaluation(gold["id"], [])
    assert prediction["status"] == "needs_review"
    assert prediction["fields"] == {} and prediction["details"] == []
    assert score([prediction], [gold])["accuracy"] == 0


@pytest.mark.parametrize("name", ["unit_price", "line_amount", "quantity"])
def test_bill_of_lading_detail_applicability_stays_limited(name):
    gold = next(r for r in verify_manifest(ROOT / "samples/development/manifest.json")
                if r["document_type"] == "bill_of_lading")
    data = revision_from_gold(gold).model_dump()
    data["details"] = [{"id": "row-1", "fields": {name: {
        "raw_value": "1", "normalized_value": "1", "unit": None,
        "evidence": {"kind": "cell", "sheet": "test", "cell": "A1"}}}}]
    with pytest.raises(ValidationError, match="Field not applicable"):
        ExtractionRevisionView.model_validate(data)


@pytest.mark.parametrize("value", [None, "", "   "])
def test_bill_of_lading_sku_missing_value_is_rejected(value):
    gold = next(r for r in verify_manifest(ROOT / "samples/development/manifest.json")
                if r["document_type"] == "bill_of_lading")
    data = revision_from_gold(gold).model_dump()
    data["details"] = [{"id": "row-1", "fields": {"sku": {
        "raw_value": value, "normalized_value": value, "unit": None,
        "evidence": {"kind": "cell", "sheet": "test", "cell": "A1"}}}}]
    with pytest.raises(ValidationError):
        ExtractionRevisionView.model_validate(data)


def test_explicit_schema_sku_is_not_extra_or_allowed_to_disagree():
    gold, p = example()
    p[0]["details"][0]["fields"]["sku"] = {"value": "A"}
    assert score(p, gold)["denominator"] == 5
    assert score(p, gold)["accuracy"] == 1
    p[0]["details"][0]["fields"]["sku"]["value"] = "B"
    with pytest.raises(ValueError):
        score(p, gold)


def test_schema_export_preserves_raw_weight_unit_for_single_normalization():
    record = {"document_type": "bill_of_lading", "fields": {
        "document_number": {"value": "BL-1"}, "shipper": {"value": "S"}, "consignee": {"value": "C"},
        "port_of_loading": {"value": "P"}, "port_of_discharge": {"value": "Q"},
        "package_count": {"value": "2", "unit": "carton"}, "gross_weight": {"value": "2.5", "unit": "kg"},
        "container_number": {"value": "CONT-1"}}, "details": []}
    revision = revision_from_gold(record)
    revision.fields["gross_weight"].raw_value = "2500"
    revision.fields["gross_weight"].unit = "g"
    revision = ExtractionRevisionView.model_validate(revision.model_dump())
    gold = [{**record, "id": "w", "format": "pdf", "required": list(record["fields"]), "differences": [], "negative": False}]
    assert score([revision.to_evaluation("w", [])], gold)["accuracy"] == 1


@pytest.mark.parametrize("mutation", ["unknown_unit", "sku_conflict", "no_sku", "unsuccessful_values", "invalid_decimal"])
def test_cli_keeps_invalid_input_exit_two(mutation, tmp_path):
    gold, p = example()
    detail = p[0]["details"][0]
    if mutation == "unknown_unit":
        detail["fields"]["unit"] = {"value": "crate"}
    elif mutation == "sku_conflict":
        detail["fields"]["sku"] = {"value": "B"}
    elif mutation == "no_sku":
        del detail["sku"]
    elif mutation == "unsuccessful_values":
        p[0]["status"] = "needs_review"
    else:
        detail["fields"]["quantity"] = {"value": "NaN"}
    g, pred, out = [tmp_path / name for name in ("gold.json", "pred.json", "out.json")]
    g.write_text(json.dumps(gold))
    pred.write_text(json.dumps(p))
    result = subprocess.run([sys.executable, str(ROOT / "eval/score.py"), "--predictions", str(pred),
                             "--gold", str(g), "--output", str(out)], capture_output=True)
    assert result.returncode == 2
    assert json.loads(out.read_text())["status"] == "invalid_input"


def test_freeze_v2_only_corrects_required_metadata_and_tracks_hashes():
    import hashlib

    ledger = json.loads((ROOT / "eval/freeze-corrections-v2.json").read_text(encoding="utf-8"))
    for change in ledger["changes"]:
        assert hashlib.sha256((ROOT / change["path"]).read_bytes()).hexdigest() == change["new_sha256"]
    for path, expected in ledger["unchanged"].items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == expected
    for split in ("development", "acceptance"):
        records = verify_manifest(ROOT / "samples" / split / "manifest.json")
        changes = ledger["added_required_sku"][split]
        assert len(changes) == 22 and sum(map(len, changes.values())) == 44
        for record in records:
            for path in changes.get(record["id"], []):
                assert path in record["required"]

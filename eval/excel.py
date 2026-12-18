"""Offline frozen XLSX evidence only; never runs OCR or a provider."""
import argparse
import json
from decimal import Decimal
from hashlib import file_digest, sha256
from pathlib import Path
from uuid import uuid4

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string

from app.domain.audits.rules import arithmetic
from app.domain.documents.excel import DETAILS, HEADERS
from app.domain.documents.files import validate_file
from app.domain.documents.normalization import normalize_value
from app.domain.documents.schemas import ExtractionRevisionView
from eval.score import score, verify_manifest


def parse_frozen(path, kind, *, dataset="development"):
    from app.domain.documents.files import FROZEN_ROOT

    if dataset not in {"development", "acceptance"}:
        raise ValueError("Invalid frozen Excel dataset")
    manifest = FROZEN_ROOT / f"samples/{dataset}/manifest.json"
    raw = manifest.read_bytes()
    anchor = json.loads((FROZEN_ROOT / "eval/manifest.json").read_bytes())
    if sha256(raw).hexdigest() != anchor["sets"][dataset]["manifest_sha256"]:
        raise ValueError("Frozen Excel manifest changed")
    with path.open("rb") as source:
        fingerprint = file_digest(source, "sha256").hexdigest()
    if not any(item["sha256"] == fingerprint and item["format"] == "xlsx" and item["document_type"] == kind
               for item in json.loads(raw)["files"]):
        raise ValueError("Workbook is outside the selected frozen dataset")
    validate_file(path, ".xlsx", kind, development_only=dataset == "development")
    labels = {"document_number": "单号 Document No", "date": "日期 Date", "seller": "卖方 Seller",
              "buyer": "买方 Buyer", "shipper": "发货人 Shipper", "consignee": "收货人 Consignee",
              "currency": "币种 Currency", "trade_basis": "贸易口径 Basis", "total_amount": "总额 Total",
              "package_count": "箱数 Cartons", "gross_weight": "毛重 Gross kg", "net_weight": "净重 Net kg"}
    with path.open("rb") as stream:
        book = load_workbook(stream, read_only=True, data_only=False, keep_links=False)
        try:
            sheet = book["单证"]
            sheet.reset_dimensions()
            cells = {c.coordinate: str(c.value) for row in sheet for c in row if c.value is not None}

            def field(name, cell, unit=None):
                raw = cells[cell]
                return {"raw_value": raw, "normalized_value": normalize_value(name, raw, unit), "unit": unit,
                        "evidence": {"kind": "cell", "sheet": "单证", "cell": cell}}

            fields = {}
            for row in range(3, 9):
                for label_col, value_col in (("A", "B"), ("D", "E")):
                    for name in HEADERS[kind]:
                        if cells.get(f"{label_col}{row}") == labels[name]:
                            unit = "kg" if name.endswith("weight") else "carton" if name == "package_count" else None
                            fields[name] = field(name, f"{value_col}{row}", unit)
            details = []
            for row in sorted({coordinate_from_string(cell)[1] for cell in cells if coordinate_from_string(cell)[1] >= 10}):
                if f"A{row}" not in cells:
                    continue
                values = {name: field(name, f"{chr(65 + col)}{row}", cells[f"C{row}"] if name in {"quantity", "packing_quantity"} else None)
                          for col, name in enumerate(DETAILS[kind][:6]) if f"{chr(65 + col)}{row}" in cells}
                details.append({"id": f"row-{row}", "fields": values})
            revision = ExtractionRevisionView(id=uuid4(), document_id=uuid4(), document_type=kind,
                document_version=1, version=1, modified_by=None, origin="automatic", fields=fields, details=details)
            revision.validate_sources(None, {f"单证!{c}": v for c, v in cells.items()})
            return revision, cells
        finally:
            book.close()


def evaluate_excel(manifest_path: Path, *, dataset="development"):
    gold = verify_manifest(manifest_path)
    manifest = json.loads(manifest_path.read_text())
    if manifest["split"] != dataset:
        raise ValueError("Excel manifest does not match the selected dataset")
    baseline = {r["id"]: r for r in json.loads((manifest_path.parent / manifest["task_baselines"]["path"]).read_text())}
    predictions, evidence = [], []
    for entry in manifest["files"]:
        if entry["format"] != "xlsx":
            continue
        revision, cells = parse_frozen(manifest_path.parent / entry["path"], entry["document_type"], dataset=dataset)
        findings = []
        if entry["document_type"] == "invoice":
            arithmetic(revision, lambda rule, status, *args, target=findings, **kwargs: target.append({"rule": "invoice_arithmetic", "status": status}))
        else:
            expected = {i["sku"]: Decimal(i["quantity"]) for i in baseline[entry["id"]]["items"]}
            actual = {}
            for detail in revision.details:
                sku = detail.fields["sku"].normalized_value
                actual[sku] = actual.get(sku, Decimal(0)) + Decimal(detail.fields["packing_quantity"].normalized_value)
            findings.append({"rule": "packing_balance", "status": "passed" if actual == expected else "difference"})
        predictions.append(revision.to_evaluation(entry["id"], findings))
        evidence.append({"id": entry["id"], "sha256": entry["sha256"], "cells": cells,
                         "revision": revision.model_dump(mode="json")})
    ids = {p["id"] for p in predictions}
    return {"status": "PARTIAL_OFFLINE", "files": len(predictions), "real_model_calls": 0, "ocr_calls": 0,
            "scope": f"{dataset} XLSX only. PDF/JPG/PNG are outside this report.",
            "metrics": score(predictions, [g for g in gold if g["id"] in ids]), "evidence": evidence,
            "predictions": predictions}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(evaluate_excel(args.manifest), ensure_ascii=False, indent=2), encoding="utf-8")

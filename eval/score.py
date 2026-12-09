"""冻结合成集 exact-match 评分；不执行提取，不读取产品答案。"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.domain.documents.normalization import QUANTITY_UNITS, normalize_value  # noqa: E402

STATUSES = {"succeeded", "failed", "needs_review"}
FINDING_STATUSES = {"difference", "needs_review", "passed", "not_applicable", "not_executed"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_manifest(path: Path) -> list[dict]:
    frozen = json.loads((ROOT / "eval/manifest.json").read_text(encoding="utf-8"))
    if digest(ROOT / "eval/freeze-corrections-v2.json") != frozen["corrections_sha256"]:
        raise ValueError("Freeze correction record changed")
    key = path.parent.name
    if key not in frozen["sets"] or digest(path) != frozen["sets"][key]["manifest_sha256"]:
        raise ValueError("Manifest hash mismatch")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for name in ("source_originals", "task_baselines"):
        if name in manifest:
            source = (path.parent / manifest[name]["path"]).resolve()
            if not source.is_relative_to(path.parent.resolve()) or digest(source) != manifest[name]["sha256"]:
                raise ValueError("Source/baseline hash mismatch")
    for entry in manifest["files"]:
        file = (path.parent / entry["path"]).resolve()
        if not file.is_relative_to(path.parent.resolve()) or digest(file) != entry["sha256"]:
            raise ValueError("Fixture hash mismatch")
    gold_path = path.parent / manifest["gold"]["path"]
    if not gold_path.resolve().is_relative_to(path.parent.resolve()):
        raise ValueError("Invalid gold path")
    if digest(gold_path) != manifest["gold"]["sha256"]:
        raise ValueError("Gold hash mismatch")
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    if {g["id"] for g in gold} != {f["id"] for f in manifest["files"]} or len(gold) != len(manifest["files"]):
        raise ValueError("Manifest/gold identifiers mismatch")
    if digest(ROOT / "eval/normalization.json") != frozen["normalization_sha256"]:
        raise ValueError("Normalization rules changed")
    return gold


def _fields(fields):
    if not isinstance(fields, dict):
        raise ValueError("Fields must be an object")
    for key, value in fields.items():
        if not isinstance(key, str) or not key or "/" in key or "#" in key or not isinstance(value, dict) or set(value) - {"value", "unit"} or "value" not in value:
            raise ValueError("Invalid field shape")
        if not isinstance(value["value"], str) or not value["value"].strip() or ("unit" in value and value["unit"] is not None and not isinstance(value["unit"], str)):
            raise ValueError("Expected nonempty string field value and explicit unit")


def _validate(records, prediction):
    if not isinstance(records, list):
        raise ValueError("Expected list of records")
    identifiers = set()
    for record in records:
        required = {"id", "origin", "status", "fields", "details", "findings"} if prediction else {"id", "document_type", "format", "fields", "details", "required", "differences", "negative"}
        allowed = required if prediction else required | {"layout"}
        if not isinstance(record, dict) or not required <= record.keys() or record.keys() - allowed:
            raise ValueError("Invalid record shape")
        identifier = record["id"]
        if not isinstance(identifier, str) or not identifier or identifier in identifiers:
            raise ValueError("Missing or duplicate document identifier")
        identifiers.add(identifier)
        _fields(record["fields"])
        if not isinstance(record["details"], list):
            raise ValueError("Details must be a list")
        for detail in record["details"]:
            if not isinstance(detail, dict) or set(detail) != {"sku", "fields"} or not isinstance(detail["sku"], str) or not detail["sku"].strip():
                raise ValueError("Invalid detail")
            _fields(detail["fields"])
            if "/" in detail["sku"] or "#" in detail["sku"]:
                raise ValueError("Reserved characters in SKU")
            if "sku" in detail["fields"] and _canonical("sku", detail["fields"]["sku"]) != (normalize_value("sku", detail["sku"], None), None):
                raise ValueError("Detail SKU disagrees with outer SKU")
        if prediction:
            if record["origin"] not in {"automatic", "manual"} or record["status"] not in STATUSES:
                raise ValueError("Invalid origin/status")
            if record["status"] != "succeeded" and (record["fields"] or record["details"]):
                raise ValueError("Unsuccessful prediction must not carry successful values")
            if not isinstance(record["findings"], list):
                raise ValueError("Findings must be a list")
            rules = set()
            for finding in record["findings"]:
                if not isinstance(finding, dict) or set(finding) != {"rule", "status"} or not isinstance(finding["rule"], str) or not finding["rule"] or finding["status"] not in FINDING_STATUSES or finding["rule"] in rules:
                    raise ValueError("Invalid or duplicate finding")
                rules.add(finding["rule"])
        else:
            if record["document_type"] not in {"invoice", "packing_list", "bill_of_lading", "customs_declaration"} or record["format"] not in {"pdf", "jpg", "png", "xlsx"} or not isinstance(record["negative"], bool):
                raise ValueError("Invalid gold metadata")
            if not isinstance(record["required"], list) or not isinstance(record["differences"], list) or any(not isinstance(v, str) for v in record["required"] + record["differences"]):
                raise ValueError("Invalid gold expectations")
            if len(set(record["required"])) != len(record["required"]) or len(set(record["differences"])) != len(record["differences"]):
                raise ValueError("Duplicate gold expectations")
            if len({d["sku"] for d in record["details"]}) != len(record["details"]):
                raise ValueError("Ambiguous gold SKU")


def _canonical(name, field):
    value = normalize_value(name, field["value"], field.get("unit"))
    unit = field.get("unit")
    if name in {"gross_weight", "net_weight"}:
        unit = "kg"
    elif name in {"length", "width", "height"}:
        unit = "cm"
    elif unit in QUANTITY_UNITS:
        unit = QUANTITY_UNITS[unit]
    return value, unit


def _flatten(record):
    flat = {name: (name, value, False) for name, value in record["fields"].items()}
    counts = Counter()
    for detail in record["details"]:
        sku = detail["sku"]
        counts[sku] += 1
        suffix = "" if counts[sku] == 1 else f"#duplicate{counts[sku]}"
        prefix = f"details/{sku}{suffix}"
        flat[prefix] = ("sku", {"value": sku}, True)
        for name, value in detail["fields"].items():
            if name == "sku":
                continue
            flat[f"{prefix}/{name}"] = (name, value, True)
    return flat


def _summary(correct, denominator):
    return {"correct": correct, "denominator": denominator, "accuracy": correct / denominator if denominator else None}


def score(predictions: list[dict], gold: list[dict]) -> dict:
    _validate(gold, False)
    _validate(predictions, True)
    gold_ids = {g["id"] for g in gold}
    if {p["id"] for p in predictions} - gold_ids:
        raise ValueError("Unknown prediction document")
    predicted = {p["id"]: p for p in predictions}
    totals, details = [0, 0], [0, 0]
    groups = {"by_type": {}, "by_format": {}}
    errors, excluded = [], []
    covered = required_count = hits = expected_count = false_positives = normal_count = normal_false = 0
    negative_correct = negative_count = 0
    for g in gold:
        p = predicted.get(g["id"])
        if p and p["origin"] == "manual":
            excluded.append(p["id"])
            p = None
        if g["negative"]:
            negative_count += 1
            negative_correct += int(p is not None and p["status"] in {"failed", "needs_review"})
            continue
        expected = _flatten(g)
        if set(g["required"]) - expected.keys():
            raise ValueError("Required field missing from gold")
        actual = _flatten(p) if p is not None and p["status"] == "succeeded" else {}
        # 无效数值/未知单位是输入错误，不伪装成评分成功。
        for name, value, _ in actual.values():
            _canonical(name, value)
        local = [0, 0]
        for path in sorted(expected.keys() | actual.keys()):
            e, a = expected.get(path), actual.get(path)
            match = e is not None and a is not None and _canonical(e[0], e[1]) == _canonical(a[0], a[1])
            local[0] += int(match)
            local[1] += 1
            entry = e if e is not None else a
            if entry[2]:
                details[0] += int(match)
                details[1] += 1
            if path in g["required"]:
                required_count += 1
                covered += int(a is not None)
            if not match:
                errors.append({"id": g["id"], "field": path, "kind": "extra" if e is None else "missing" if a is None else "wrong", "expected": e[1] if e else None, "actual": a[1] if a else None})
        for i in (0, 1):
            totals[i] += local[i]
        for group, value in (("by_type", g["document_type"]), ("by_format", g["format"])):
            counter = groups[group].setdefault(value, [0, 0])
            for i in (0, 1):
                counter[i] += local[i]
        found = {f["rule"] for f in p["findings"] if f["status"] == "difference"} if p is not None and p["status"] == "succeeded" else set()
        expected_rules = set(g["differences"])
        hits += len(found & expected_rules)
        expected_count += len(expected_rules)
        false_positives += len(found - expected_rules)
        if not expected_rules:
            normal_count += 1
            normal_false += int(bool(found))
    result = {**_summary(*totals), "details": _summary(*details), "errors": errors, "excluded_manual": excluded,
              "required_coverage": {"covered": covered, "denominator": required_count, "coverage": covered / required_count if required_count else None},
              "differences": {"hits": hits, "denominator": expected_count, "false_positives": false_positives, "normal_documents": normal_count, "normal_false_positive_documents": normal_false},
              "negative": {"correct": negative_correct, "denominator": negative_count},
              "scope": "仅冻结合成输入；非生产识别率。评分输入来源真实性须由真实运行记录证明。"}
    for group, counters in groups.items():
        result[group] = {key: _summary(*count) for key, count in counters.items()}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--predictions", required=True, type=Path)
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        raw_gold = json.loads(args.gold.read_text(encoding="utf-8"))
        gold = verify_manifest(args.gold) if isinstance(raw_gold, dict) else raw_gold
        result = score(json.loads(args.predictions.read_text(encoding="utf-8")), gold)
        diff = result["differences"]
        passed = result["accuracy"] is not None and result["accuracy"] >= .95 and diff["hits"] == diff["denominator"] and diff["false_positives"] == 0 and result["negative"]["correct"] == result["negative"]["denominator"]
        result["status"] = "threshold_met_for_supplied_predictions" if passed else "threshold_not_met"
        code = 0 if passed else 1
    except (ValueError, OSError, TypeError, KeyError) as exc:
        result = {"status": "invalid_input", "error": str(exc)}
        code = 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())

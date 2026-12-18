"""Opt-in probe for a single extract in the serial DEV runner, never the API.

For a plan explicitly specifying dataset=development, inside bounded_execute:

    with observe_dev_extract(plan, gateway, normalizer=normalization) as facts:
        result = execute(provider, item, "extract")
    # Store facts separately from the result; an empty dict means unobserved.

Do not wrap tools, cached results or concurrent calls. No dispatch or scoring here.
"""
import json
import re
from contextlib import contextmanager, nullcontext
from unittest.mock import patch

from pydantic import ValidationError

_NORMALIZATION_FIELDS = frozenset({
    "date", "unit", "quantity", "package_count", "unit_price", "line_amount", "total_amount",
    "gross_weight", "net_weight", "length", "width", "height", "packing_quantity",
})
_NORMALIZATION_REASONS = {
    "Unknown quantity unit": "unit",
    "Unknown weight unit": "unit",
    "Unknown dimension unit": "unit",
    "Expected explicit finite decimal string": "numeric",
    "Invalid decimal": "numeric",
    "Non-finite decimal": "numeric",
    "Ambiguous date": "date",
    "Missing value": "missing_value",
}


def _raw_field_facts(content, document_type, ocr, result):
    from app.domain.documents.schemas import FIELD_PROFILES

    # The strict raw-v2 validator already accepted the shape. Use the original
    # references because validation replaces rejected ones with UnknownEvidence.
    raw = json.loads(content)
    pages = {page["page"]: page for page in (ocr or {}).get("pages", [])}
    tokens = {(page["page"], token["id"]): token for page in pages.values() for token in page["tokens"]}
    profile = FIELD_PROFILES[document_type]
    header_fields = result.get("ocr_header_fields")
    original_header = result["fields"] if header_fields else raw["fields"]
    groups = [("fields", original_header, result["fields"], profile["required"])]
    if result.get("ocr_detail_rows"):
        groups += [
            (f"details/{index}", row["fields"], row["fields"], profile["detail_required"] | {"sku"})
            for index, row in enumerate(result["details"], 1)
        ]
    else:
        groups += [
            (f"details/{index}", source["fields"], row["fields"], profile["detail_required"] | {"sku"})
            for index, (source, row) in enumerate(zip(raw["details"], result["details"], strict=True), 1)
        ]
    reports = []
    if profile["detail_required"] and not result["details"]:
        reports.append({"path": "details", "status": "model_omitted_required"})
    for prefix, original, final, required in groups:
        for name in sorted(final.keys() | required):
            row = {"path": f"{prefix}/{name}"}
            reports.append(row)
            if name not in final:
                row["status"] = "model_omitted_required"
                continue
            before = original[name]["evidence"]
            after = final[name]["evidence"]
            if before["kind"] == "tokens":
                page_number = before["page"]
                ids = before["token_ids"]
                missing = 0
                refs = []
                for token_id in ids:
                    token = tokens.get((page_number, token_id))
                    if token is None or len(token["bbox"]) != 4:
                        missing += 1
                        continue
                    x, y, right, bottom = token["bbox"]
                    cells = []
                    for number, table in enumerate(pages[page_number]["tables"], 1):
                        boxes = [cell["bbox"] for cell in table["cells"]]
                        rows = sorted({b[1] for b in boxes})
                        columns = sorted({b[0] for b in boxes})
                        cells.extend([number, rows.index(top) + 1, columns.index(left) + 1]
                                     for left, top, end, base in boxes
                                     if x < end and right > left and y < base and bottom > top)
                    # Only share worker-style identifiers from actual OCR, not model strings.
                    ref = {"cells": cells}
                    if re.fullmatch(r"t[0-9]{1,8}", token_id):
                        ref["token"] = token_id
                    refs.append(ref)
                row.update(page=page_number if page_number in pages else None,
                           references=refs, unknown_references=missing)
            if after["kind"] != "unknown":
                if prefix == "fields" and header_fields:
                    row["status"] = "ocr_header_verified"
                elif result.get("ocr_detail_rows") and prefix.startswith("details/"):
                    row["status"] = "ocr_table_verified"
                else:
                    row["status"] = "validated" if before == after else "citation_repaired"
            elif before["kind"] == "unknown":
                row["status"] = "model_marked_unknown"
            elif after["reason"] in {"unresolved_packing_unit", "conflicting_amount_currency"}:
                row["status"] = after["reason"]
            elif before["kind"] != "tokens":
                row["status"] = "unsupported_evidence_kind"
            elif row["unknown_references"]:
                row["status"] = "unresolvable_token"
            elif len(set(ids)) < len(ids):
                row["status"] = "repeated_token_reference"
            else:
                row["status"] = "ocr_source_rejected"
    return reports


@contextmanager
def observe_dev_extract(plan, gateway, *, normalizer=None):
    if plan.get("dataset") != "development":
        raise ValueError("Explicit development plan required")
    facts = {}
    validate = gateway.validated_structure
    save = gateway.save_evaluation

    def observe_validation(*args, **kwargs):
        try:
            result = validate(*args, **kwargs)
        except ValidationError as error:
            first = error.errors(include_input=False, include_context=False, include_url=False)[0]
            if first["type"] == "json_invalid":
                facts["reason"] = "invalid_json"
            elif error.title == "ExtractionRevisionView" and first["type"] == "value_error":
                if first["msg"].startswith(("Value error, Field not applicable", "Value error, Duplicate detail")):
                    facts["reason"] = "revision_rule"
                else:
                    facts["reason"] = "normalization"
            else:
                facts["reason"] = "shape"
            raise
        groups = [result["fields"], *(row["fields"] for row in result["details"])]
        facts.update(missing_required=len(result["missing_required"]),
                     unknown_evidence=sum(field["evidence"]["kind"] == "unknown"
                                          for group in groups for field in group.values()),
                     needs_review=len(result["needs_review"]))
        if kwargs.get("raw_v2"):
            content, document, ocr = args[:3]
            facts["fields"] = _raw_field_facts(content, document.document_type, ocr, result)
        return result

    def observe_save(session, job_id, request, binding, document, ocr, envelope, *args, **kwargs):
        if binding["mode"] == "extract":
            choices = envelope.get("choices")
            choice = choices[0] if isinstance(choices, list) and choices else None
            if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
                facts["reason"] = "response_shape"
            elif choice["message"].get("tool_calls"):
                facts["reason"] = "unexpected_tools"
            elif choice.get("finish_reason") != "stop":
                facts["reason"] = "length" if choice.get("finish_reason") == "length" else "non_stop"
            elif "content" not in choice["message"]:
                facts["reason"] = "response_shape"
        return save(session, job_id, request, binding, document, ocr, envelope, *args, **kwargs)

    normalization_hook = nullcontext()
    if normalizer is not None:
        normalize = normalizer.normalize_value

        def observe_normalization(name, value, unit):
            try:
                return normalize(name, value, unit)
            except ValueError as error:
                facts["normalization_error"] = {
                    "field": name if name in _NORMALIZATION_FIELDS else "other",
                    "category": _NORMALIZATION_REASONS.get(str(error), "date" if name == "date" else "other"),
                }
                raise

        normalization_hook = patch.object(normalizer, "normalize_value", observe_normalization)

    with patch.object(gateway, "save_evaluation", observe_save), \
            patch.object(gateway, "validated_structure", observe_validation), normalization_hook:
        yield facts

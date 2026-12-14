"""Opt-in probe for a single extract in the serial DEV runner, never the API.

For a plan explicitly specifying dataset=development, inside bounded_execute:

    with observe_dev_extract(plan, gateway, normalizer=normalization) as facts:
        result = execute(provider, item, "extract")
    # Store facts separately from the result; an empty dict means unobserved.

Do not wrap tools, cached results or concurrent calls. No dispatch or scoring here.
"""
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

"""Opt-in probe for a single extract in the serial DEV runner, never the API.

For a plan explicitly specifying dataset=development, inside bounded_execute:

    with observe_dev_extract(plan, gateway) as facts:
        result = execute(provider, item, "extract")
    # Store facts separately from the result; an empty dict means unobserved.

Do not wrap tools, cached results or concurrent calls. No dispatch or scoring here.
"""
from contextlib import contextmanager
from unittest.mock import patch

from pydantic import ValidationError


@contextmanager
def observe_dev_extract(plan, gateway):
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

    with patch.object(gateway, "save_evaluation", observe_save), \
            patch.object(gateway, "validated_structure", observe_validation):
        yield facts

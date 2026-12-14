"""Synthetic provider responses only. No provider client, key, or database."""
import unittest
from types import SimpleNamespace

from pydantic import BaseModel, ValidationError, model_validator

from eval.dev_diagnostics import observe_dev_extract


class Structure(BaseModel):
    fields: dict


class ExtractionRevisionView(BaseModel):
    valid: bool

    @model_validator(mode="after")
    def check(self):
        if not self.valid:
            raise ValueError("Normalized value does not match raw value")
        return self


class DevDiagnostics(unittest.TestCase):
    def setUp(self):
        self.plan = {"dataset": "development"}
        self.calls = 0

        def validate(content):
            self.calls += 1
            fields = Structure.model_validate_json(content).fields
            ExtractionRevisionView(valid=fields.get("valid", True))
            return {"fields": {"private": {"evidence": {"kind": "unknown"}}},
                    "details": [], "missing_required": ["private"], "needs_review": ["private"]}

        def save(_session, _job, _req, _binding, _doc, _ocr, envelope):
            choice = envelope["choices"][0]
            if choice["finish_reason"] != "stop" or choice["message"].get("tool_calls"):
                raise ValueError("private")
            return self.gateway.validated_structure(choice["message"]["content"])

        self.gateway = SimpleNamespace(validated_structure=validate, save_evaluation=save)

    def extract(self, content, finish="stop", tools=None):
        choice = {"finish_reason": finish, "message": {"content": content, "tool_calls": tools}}
        return self.gateway.save_evaluation(None, None, None, {"mode": "extract"}, None, None, {"choices": [choice]})

    def test_redacted_classification_preserves_failures(self):
        original = vars(self.gateway).copy()
        for content, reason in [('{"private":', "invalid_json"), ('{"private":1}', "shape"),
                                ('{"fields":{"valid":false}}', "normalization")]:
            with self.subTest(reason=reason), self.assertRaises(ValidationError):
                with observe_dev_extract(self.plan, self.gateway) as facts:
                    self.extract(content)
            self.assertEqual(facts, {"reason": reason})
            self.assertEqual(vars(self.gateway), original)
        self.assertEqual(self.calls, 3)

    def test_stop_and_tools_do_not_reach_validation(self):
        for finish, tools, reason in [("length", None, "length"), ("private", None, "non_stop"),
                                      ("stop", ["private"], "unexpected_tools")]:
            with self.assertRaisesRegex(ValueError, "private"):
                with observe_dev_extract(self.plan, self.gateway) as facts:
                    self.extract("private", finish, tools)
            self.assertEqual(facts, {"reason": reason})
        self.assertEqual(self.calls, 0)

    def test_only_counts_and_one_validation(self):
        with observe_dev_extract(self.plan, self.gateway) as facts:
            result = self.extract('{"fields":{}}')
        self.assertEqual(facts, {"missing_required": 1, "unknown_evidence": 1, "needs_review": 1})
        self.assertEqual(result["missing_required"], ["private"])
        self.assertEqual(self.calls, 1)

    def test_optional_normalizer_reports_only_known_field_and_category(self):
        for name, message, expected in (
            ("gross_weight", "Unknown weight unit", {"field": "gross_weight", "category": "unit"}),
            ("line_amount", "Expected explicit finite decimal string", {"field": "line_amount", "category": "numeric"}),
            ("private-field", "private error text", {"field": "other", "category": "other"}),
        ):
            with self.subTest(field=name):
                def original(_name, _value, _unit):
                    raise ValueError(message)

                normalizer = SimpleNamespace(normalize_value=original)
                self.gateway.validated_structure = lambda _: normalizer.normalize_value(name, "private-value", None)
                with observe_dev_extract(self.plan, self.gateway, normalizer=normalizer) as facts:
                    with self.assertRaisesRegex(ValueError, message):
                        self.extract("{}")
                self.assertEqual(facts["normalization_error"], expected)
                self.assertEqual(vars(normalizer), {"normalize_value": original})
                self.assertNotIn("private", repr(facts))

    def test_requires_explicit_development(self):
        for plan in ({}, {"dataset": "other"}):
            with self.assertRaises(ValueError):
                with observe_dev_extract(plan, self.gateway):
                    self.fail("non-development plan")

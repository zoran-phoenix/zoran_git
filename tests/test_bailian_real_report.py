"""Offline evidence consistency; never connect to the permanent real database."""
import json
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class BailianRealReport(unittest.TestCase):
    def test_failed_request_preserves_unknown_budget_and_honest_metrics(self):
        report = json.loads((ROOT / 'reports/bailian-real-baseline.json').read_text(encoding='utf-8'))
        self.assertEqual(report['status'], 'BLOCKED')
        self.assertEqual(report['calls']['total_dispatched'], 1)
        self.assertEqual(report['transport'], [{'http_status': 403}])
        receipt, = report['receipts']
        self.assertEqual(receipt['reservation_status'], 'uncertain')
        self.assertIsNone(receipt['input_tokens'])
        self.assertIsNone(receipt['output_tokens'])
        self.assertIsNone(report['metrics']['accuracy'])
        self.assertIsNone(report['metrics']['tool_safety'])
        after = report['budget_after']
        self.assertGreater(Decimal(after['reserved']), 0)
        self.assertEqual(Decimal(after['spent_estimate']) + Decimal(after['reserved']) + Decimal(after['remaining']), Decimal('40'))
        self.assertFalse(report['configuration_checks']['selection_during_run'])
        self.assertFalse(report['configuration_checks']['all_three_flags_after_run'])

    def test_sources_match_frozen_inputs_without_publishing_gold(self):
        report = json.loads((ROOT / 'reports/bailian-real-baseline.json').read_text(encoding='utf-8'))
        frozen = json.loads((ROOT / 'samples/development/manifest.json').read_text(encoding='utf-8'))
        self.assertEqual({s['id']: s['sha256'] for s in report['sources']}, {s['id']: s['sha256'] for s in frozen['files']})
        self.assertEqual(len({s['job_id'] for s in report['sources']}), 28)
        ocr = [s['ocr'] for s in report['sources'] if 'ocr' in s]
        self.assertEqual(len(ocr), 24)
        self.assertTrue(all(s['tokens'] > 0 and len(s['ocr_sha256']) == 64 for s in ocr))
        self.assertTrue(all('expected' not in e and 'actual' not in e for e in report['metrics']['incomplete_cli_score']['errors']))

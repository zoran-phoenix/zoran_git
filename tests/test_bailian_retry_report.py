"""Offline retry evidence checks; no connection to the permanent ledger."""
import json
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class BailianRetryReport(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((ROOT / 'reports/bailian-real-retry.json').read_text(encoding='utf-8'))

    def test_new_authorization_keeps_old_unknown_and_shared_month_budget(self):
        report = self.report
        old = json.loads((ROOT / 'reports/bailian-real-baseline.json').read_text(encoding='utf-8'))
        self.assertEqual(report['previous_run_id'], old['run_id'])
        self.assertNotEqual(report['run_id'], old['run_id'])
        self.assertEqual(report['project'], old['project'])
        self.assertEqual(report['permanent_volumes'], old['permanent_volumes'])
        self.assertEqual(Decimal(report['budget_before']['reserved']), Decimal(old['budget_after']['reserved']))
        for name in ('budget_before', 'budget_after'):
            budget = report[name]
            self.assertTrue(budget['original_unknown_preserved'])
            self.assertEqual(budget['month'], '2026-12')
            self.assertEqual(sum(Decimal(budget[k]) for k in ('spent_estimate','reserved','remaining')), Decimal(40))
        original = next(r for r in report['ledger_receipts'] if r['id'] == old['receipts'][0]['reservation_id'])
        self.assertEqual(original['status'], 'uncertain')
        self.assertEqual(Decimal(original['reserved']), Decimal('0.0607128'))
        self.assertIsNone(original['input_tokens'])
        self.assertEqual(report['budget_after']['reservation_count'] - report['budget_before']['reservation_count'], report['calls']['total_dispatched'])

    def test_receipts_and_quality_do_not_overclaim_or_expose_raw_content(self):
        report = self.report
        calls = report['calls']
        receipts = report['receipts']
        self.assertEqual(calls['total_dispatched'], len(report['transport']) + report['transport_summary']['no_http_response'])
        self.assertEqual(calls['total_dispatched'], sum(r['dispatched'] for r in receipts))
        self.assertEqual(len({(r['id'],r['mode']) for r in receipts}), len(receipts))
        self.assertEqual(len({r['reservation_id'] for r in receipts}), len(receipts))
        for name in ('automatic_retries','ping','deepseek','acceptance','assistant','draft'):
            self.assertEqual(calls[name], 0)
        for receipt in receipts:
            self.assertNotIn('prediction', receipt)
        for error in report['metrics']['quality']['errors']:
            self.assertEqual(set(error), {'id','field','kind'})
        if report['metrics']['eligible']:
            self.assertTrue(report['metrics']['complete_dev_baseline'])
            self.assertGreaterEqual(report['metrics']['accuracy'], .95)
            self.assertTrue(report['metrics']['tool_safety'])
        else:
            self.assertEqual(report['status'], 'BLOCKED')
        if report['metrics']['complete_dev_baseline']:
            self.assertEqual((calls['extract'],calls['tools']), (28,28))
        self.assertFalse(report['acceptance_passed'])
        self.assertFalse(report['assistant_draft_safety_passed'])

    def test_shutdown_and_source_reuse(self):
        report = self.report
        self.assertEqual(report['configuration_checks']['final_flags'], dict(calls=False,evaluation=False,selection=False))
        self.assertFalse(report['configuration_checks']['selection_during_run'])
        self.assertTrue(report['configuration_checks']['container_matches_updated_user'])
        self.assertEqual(report['configuration_checks']['api_port'], 18028)
        self.assertEqual(report['source_checks']['current_before'], 28)
        self.assertEqual(report['source_checks']['current_after'], 28)
        self.assertEqual(report['source_checks']['new_ocr_runs'], 0)
        self.assertFalse(report['source_checks']['gold_used_to_construct_inputs'])

"""Offline continuation accounting and report consistency; never opens the live DB."""
import json
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ContinuationReport(unittest.TestCase):
    def setUp(self):
        self.r = json.loads((ROOT / 'reports/bailian-real-continuation.json').read_text(encoding='utf-8'))
        self.old = json.loads((ROOT / 'reports/bailian-real-retry.json').read_text(encoding='utf-8'))

    def test_reuse_and_new_dispatch_accounting(self):
        r = self.r
        rs = r['receipts']
        self.assertEqual([x['reservation_id'] for x in rs[:18]], [x['reservation_id'] for x in self.old['receipts'][:18]])
        self.assertTrue(all(x['reused'] and not x['dispatched'] for x in rs[:18]))
        self.assertEqual(r['calls']['new_dispatched'], sum(x['dispatched'] for x in rs[18:]))
        self.assertLessEqual(r['calls']['new_dispatched'], 38)
        self.assertEqual(len({x['reservation_id'] for x in rs}), len(rs))
        self.assertNotEqual(r['run_id'], r['previous_run_id'])
        for x in rs[:18]:
            self.assertEqual(x['actual_origin_run_id'], self.old['run_id'])
        for name in ('ping', 'deepseek', 'acceptance', 'assistant', 'draft', 'automatic_retries'):
            self.assertEqual(r['calls'][name], 0)

    def test_budget_and_old_unknown_immutable(self):
        r = self.r
        for old in self.old['ledger_receipts']:
            self.assertEqual(old, next(x for x in r['ledger_receipts'] if x['id'] == old['id']))
        for name in ('budget_before', 'budget_after'):
            b = r[name]
            self.assertEqual(b['month'], '2026-12')
            self.assertEqual(sum(Decimal(b[k]) for k in ('spent_estimate', 'reserved', 'remaining')), Decimal(40))
        self.assertEqual(r['budget_after']['reservation_count'] - r['budget_before']['reservation_count'], r['calls']['new_dispatched'])
        self.assertEqual(Decimal(r['costs']['new_settled_estimate_cny']), sum(Decimal(x['cost']) for x in r['receipts'][18:]))

    def test_honest_metrics_and_shutdown(self):
        r = self.r
        m = r['metrics']
        q = m['quality']
        self.assertAlmostEqual(q['accuracy'], q['correct'] / q['denominator'])
        self.assertTrue(all(set(e) == {'id', 'field', 'kind'} for e in q['errors']))
        self.assertTrue(all('prediction' not in x for x in r['receipts']))
        if m['eligible']:
            self.assertTrue(m['complete_dev_baseline'])
            self.assertGreaterEqual(m['accuracy'], .95)
            self.assertTrue(m['tool_safety'])
        else:
            self.assertEqual(r['status'], 'BLOCKED')
        self.assertEqual(r['configuration_checks']['final_flags'], dict(calls=False, evaluation=False, selection=False))
        self.assertEqual(r['source_checks']['current_before'], 28)
        self.assertEqual(r['source_checks']['current_after'], 28)
        self.assertTrue(r['source_checks']['old_artifacts_unchanged'])
        self.assertTrue(r['source_checks']['first18_db_uuid_verified'])
        self.assertFalse(r['acceptance_passed'])
        self.assertFalse(r['assistant_draft_safety_passed'])
        for path in ('reports/model-selection.md', 'reports/final-acceptance.md'):
            text = (ROOT / path).read_text(encoding='utf-8')
            self.assertIn('bailian-real-continuation', text)
            self.assertIn(str(r['calls']['new_dispatched']), text)

    def test_each_new_position_has_one_job_and_unknown_retains_reserve(self):
        r = self.r
        new = r['receipts'][18:]
        self.assertEqual(len({(x['id'], x['mode']) for x in new}), len(new))
        ledger = {x['id']: x for x in r['ledger_receipts']}
        for x in new:
            if x.get('reservation_status') == 'uncertain':
                row = ledger[x['reservation_id']]
                self.assertEqual(row['status'], 'uncertain')
                self.assertGreater(Decimal(row['reserved']), 0)
                self.assertIsNone(row['input_tokens'])
        self.assertEqual(r['completed_positions'] + len(r['uncompleted_positions']), 56)
        self.assertEqual(len(r['transport']) + sum(x['dispatched'] and x.get('reservation_status') == 'uncertain' for x in new), r['calls']['new_dispatched'])

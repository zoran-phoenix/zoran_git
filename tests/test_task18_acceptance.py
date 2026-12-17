"""Keep the acceptance map synchronized with authoritative scenario names."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AcceptanceEvidence(unittest.TestCase):
    def test_every_current_scenario_has_explicit_evidence_or_blocker(self):
        report = (ROOT / "reports/final-acceptance.md").read_text(encoding="utf-8")
        actual = re.findall(r"^\| ([a-z][a-z-]+) \| (.+?) \| (.+?) \|$", report, re.M)
        expected = []
        for spec in (ROOT / "openspec/changes/archive/2026-12-18-build-logistics-agent-demo/specs").glob("*/spec.md"):
            expected.extend((spec.parent.name, name) for name in re.findall(r"^#### Scenario: (.+)$", spec.read_text(encoding="utf-8"), re.M))
        self.assertCountEqual([(spec, name) for spec, name, _ in actual], expected)
        for _, _, evidence in actual:
            self.assertTrue(evidence.startswith(("local ", "protocol ", "BLOCKED")), evidence)
        self.assertIn("真实模型选型", report)
        self.assertIn("不能等同整体项目验收", report)

    def test_real_acceptance_gates_are_complete(self):
        tasks = (ROOT / "openspec/changes/archive/2026-12-18-build-logistics-agent-demo/tasks.md").read_text(encoding="utf-8")
        for task in ("7.5", "8.5", "9.4", "11.2", "12.1", "12.2", "12.3", "12.4"):
            self.assertRegex(tasks, rf"(?m)^- \[x\] {re.escape(task)} ")


if __name__ == "__main__":
    unittest.main()

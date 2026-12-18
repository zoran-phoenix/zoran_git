"""Validate the planning artifact against its authoritative change specs."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs/superpowers/plans/2026-12-08-build-logistics-agent-demo.md"
CHANGE = ROOT / "openspec/changes/archive/2026-12-18-build-logistics-agent-demo"


class LogisticsPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PLAN.read_text(encoding="utf-8")

    def test_every_spec_scenario_has_one_task(self):
        rows = re.findall(
            r"^\| ([a-z-]+) \| (.+?) \| Task (\d+) \|$",
            self.text,
            re.MULTILINE,
        )
        actual = [(capability, scenario) for capability, scenario, _ in rows]
        expected = []
        for spec in sorted((CHANGE / "specs").glob("*/spec.md")):
            scenarios = re.findall(
                r"^#### Scenario: (.+)$", spec.read_text(encoding="utf-8"), re.MULTILINE
            )
            expected.extend((spec.parent.name, title.strip()) for title in scenarios)
        self.assertGreater(len(expected), 0)
        self.assertCountEqual(actual, expected)
        self.assertTrue(all(1 <= int(task) <= 18 for _, _, task in rows))

    def test_tasks_have_interfaces_and_five_checkable_steps(self):
        blocks = re.split(r"(?=^### Task \d+:)", self.text, flags=re.MULTILINE)[1:]
        self.assertEqual(len(blocks), 18)
        for number, block in enumerate(blocks, 1):
            with self.subTest(task=number):
                self.assertTrue(block.startswith(f"### Task {number}:"))
                self.assertIn("**Files:**", block)
                self.assertIn("- Consumes:", block)
                self.assertIn("- Produces:", block)
                self.assertEqual(
                    re.findall(r"^- \[ \] \*\*Step (\d+):", block, re.MULTILINE),
                    ["1", "2", "3", "4", "5"],
                )
                self.assertIn("assert ", block)
                self.assertIn("uv run pytest", block)
                self.assertIn("git commit -m", block)

    def test_authoritative_sources_exist_and_task_tracking_is_valid(self):
        for filename in ("proposal.md", "design.md", "tasks.md"):
            self.assertTrue((CHANGE / filename).is_file())
        task_lines = re.findall(r"^- \[([^]]*)\] (\d+\.\d+ .+)$", (CHANGE / "tasks.md").read_text(encoding="utf-8"), re.MULTILINE)
        self.assertEqual(len(task_lines), 48)
        self.assertTrue(all(mark == "x" for mark, _ in task_lines))
        for section in ("Global Constraints", "Review Focus", "File Structure"):
            self.assertIn(f"## {section}", self.text)
        for constraint in ("40", "15 分钟", "72 小时", "95%", "3.14", "3.11"):
            self.assertIn(constraint, self.text)


if __name__ == "__main__":
    unittest.main()

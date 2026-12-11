"""Render compose privately; never print secrets or expanded configuration."""
import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class BailianConfiguration(unittest.TestCase):
    def test_real_ledger_is_external_and_paid_calls_stay_disabled(self):
        result = subprocess.run([
            "docker", "compose", "--env-file", ".env.task18", "-f", "compose.yml",
            "-f", "compose.bailian.yml", "config", "--format", "json",
        ], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            env={**__import__("os").environ, "POSTGRES_PASSWORD": "offline-test",
                 "SECRET_KEY": "offline-test", "WORKER_DB_PASSWORD": "offline-test"})
        self.assertEqual(result.returncode, 0, "compose render failed; output suppressed")
        config = json.loads(result.stdout)
        environment = config["services"]["api"]["environment"]
        for name in ("MODEL_CALLS_AUTHORIZED", "MODEL_SELECTION_VERIFIED", "MODEL_EVALUATION_AUTHORIZED"):
            self.assertEqual(environment[name], "false")
        self.assertEqual(set(json.loads(environment["MODEL_EVALUATION_CANDIDATES"])), {"qwen"})
        self.assertTrue(config["volumes"]["db-data"]["external"])
        self.assertEqual(config["volumes"]["db-data"]["name"], "wm-bailian-real-db-data")
        self.assertNotIn("test-db-data", config["volumes"])


    def test_workspace_routing_is_wired_without_arbitrary_url(self):
        base = (ROOT / "compose.yml").read_text(encoding="utf-8")
        bailian = (ROOT / "compose.bailian.yml").read_text(encoding="utf-8")
        example = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("BAILIAN_WORKSPACE_ID: ${BAILIAN_WORKSPACE_ID:-}", base)
        self.assertIn("BAILIAN_WORKSPACE_ID: ${BAILIAN_WORKSPACE_ID:-ws-vojr9kcccllpqein}", bailian)
        self.assertIn("BAILIAN_WORKSPACE_ID=", example)

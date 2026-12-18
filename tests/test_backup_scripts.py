"""Execute PowerShell guards without touching any Docker resource."""
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class BackupGuards(unittest.TestCase):
    def run_script(self, script, *args):
        return subprocess.run(
            ["pwsh", "-NoProfile", "-File", str(ROOT / "scripts" / script), *args],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        )

    def test_scripts_exist(self):
        for script in ("backup.ps1", "restore.ps1"):
            self.assertTrue((ROOT / "scripts" / script).is_file(), script)

    def test_reject_nonisolated_projects_before_docker(self):
        for script in ("backup.ps1", "restore.ps1"):
            for project in ("default", "wm-test-task10", "../escape", "wm-test-task18;evil"):
                with self.subTest(script=script, project=project):
                    result = self.run_script(script, "-Project", project)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("isolated Task18 project", result.stderr)

    def test_reject_outside_backup_path(self):
        for script in ("backup.ps1", "restore.ps1"):
            result = self.run_script(script, "-BackupPath", str(ROOT.parent / "unsafe"))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("BackupPath must be inside", result.stderr)

    def test_manifest_corruption_refused_before_target_creation(self):
        import tempfile
        import json
        root = ROOT / ".task18" / "backups"
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as directory:
            path = pathlib.Path(directory)
            (path / "manifest.json").write_text(json.dumps({"version": 1, "project": "wm-test-task18-source", "files": {"database.dump": "0" * 64}}))
            (path / "database.dump").write_bytes(b"corrupt")
            result = self.run_script("restore.ps1", "-BackupPath", directory, "-ConfirmIsolatedEmptyTarget")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Backup hash mismatch", result.stderr)


if __name__ == "__main__":
    unittest.main()

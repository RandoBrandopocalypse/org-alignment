"""The README 2-minute quickstart works as written (bash wrapper; skipped on Windows)."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


@unittest.skipIf(os.name == "nt" or not shutil.which("bash"), "claim.sh needs bash")
class QuickstartTests(unittest.TestCase):
    def test_readme_flow(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "desk").mkdir()
            env = dict(os.environ, ORG_ROOT=root)
            sh = lambda *a: subprocess.run(["bash", str(REPO / "templates/claim.sh"), *a], capture_output=True, text=True, env=env)
            self.assertEqual(sh("claim", "--topic", "write launch notes", "--owner", "agent-a", "--done-when", "notes merged", "--folder", "docs/launch").returncode, 0)
            self.assertEqual(sh("claim", "--topic", "launch notes v2", "--owner", "agent-b", "--done-when", "x", "--folder", "./docs/launch").returncode, 2)
            self.assertEqual(sh("renew", "--id", "CLM-001", "--owner", "agent-a").returncode, 0)
            p = sh("close", "--id", "CLM-001", "--owner", "agent-a", "--state", "done", "--proof", "docs/launch/NOTES.md")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(p.stdout)["claim"]["state"], "done")
        readme = (REPO / "README.md").read_text()
        self.assertIn('bash templates/claim.sh renew --id CLM-001 --owner agent-a', readme)


if __name__ == "__main__":
    unittest.main()

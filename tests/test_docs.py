"""Structural doc checks: release files exist and every skill states its requirements."""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class DocsTests(unittest.TestCase):
    def test_release_hygiene_files(self):
        for f in ("CHANGELOG.md", "SECURITY.md", "LICENSE", ".github/workflows/tests.yml", ".github/ISSUE_TEMPLATE/bug_report.md"):
            self.assertTrue((REPO / f).exists(), f)

    def test_skills_state_requirements(self):
        for p in sorted((REPO / "skills").rglob("SKILL.md")):
            with self.subTest(str(p.relative_to(REPO))):
                self.assertRegex(p.read_text(encoding="utf-8"), r"(?m)^Requires:")


if __name__ == "__main__":
    unittest.main()

"""F15, F23, F28, F30: platform requirements stated, glossary + 2-minute quickstart,
release hygiene files, consistent LICENSE holder."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


class DocsTests(unittest.TestCase):
    def readme(self):
        return (REPO / "README.md").read_text(encoding="utf-8")

    def test_readme_header(self):
        r = self.readme()
        self.assertRegex(r, r"\*\*What it is:\*\*")
        self.assertRegex(r, r"\*\*Requires:\*\*")
        self.assertIn("## 2-minute quickstart", r)
        self.assertIn("## What this does NOT do", r)
        self.assertRegex(r, r"badge/status-experimental")

    def test_glossary(self):
        g = (REPO / "GLOSSARY.md").read_text(encoding="utf-8")
        for term in ("A0 / A1 / A2", "S0 – S5", "1:1", "HALT", "Claim"):
            self.assertIn(term, g)

    def test_release_hygiene_files(self):
        for f in ("CHANGELOG.md", "SECURITY.md", "LICENSE", ".github/workflows/tests.yml", ".github/ISSUE_TEMPLATE/bug_report.md"):
            self.assertTrue((REPO / f).exists(), f)
        wf = (REPO / ".github/workflows/tests.yml").read_text()
        for needle in ("ubuntu-latest", "macos-latest", "windows-latest", '"3.10"', '"3.13"', "unittest discover -s tests"):
            self.assertIn(needle, wf)

    def test_license_holder(self):
        self.assertEqual((REPO / "LICENSE").read_text().splitlines()[2], "Copyright (c) 2026 RandoBrandopocalypse")

    def test_skills_state_requirements(self):
        for p in sorted((REPO / "skills").rglob("SKILL.md")):
            with self.subTest(str(p.relative_to(REPO))):
                self.assertRegex(p.read_text(encoding="utf-8"), r"(?m)^Requires:")

    def test_no_profanity_in_skill_text(self):
        for p in REPO.rglob("*.md"):
            if ".git" in p.parts:
                continue
            self.assertNotRegex(p.read_text(encoding="utf-8"), r"DOGSHIT|dogshit", str(p))


if __name__ == "__main__":
    unittest.main()

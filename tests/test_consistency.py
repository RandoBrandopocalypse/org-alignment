"""F14: one canonical approval rule (A0/A1/A2), one source-tier scale (S0-S5) and one
claims spec, identical across org-alignment and no-bullshit-goggles; no old T-tier names."""
import hashlib
import os
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SIBLING_NAMES = {"org-alignment": "no-bullshit-goggles", "no-bullshit-goggles": "org-alignment"}


def sibling_root():
    name = SIBLING_NAMES.get(REPO.name)
    if not name:
        return None
    for base in filter(None, [os.environ.get("SIBLINGS_DIR"), str(REPO.parent)]):
        p = Path(base)
        p = p if p.is_absolute() else REPO / p
        if (p / name / "SPEC.md").exists():
            return p / name
    return None


def docs(root):
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix in {".md", ".txt", ".json", ".yaml", ".py"} and not {".git", "tests", "__pycache__"} & set(p.parts):
            if p.name != "CHANGELOG.md":
                yield p


class ConsistencyTests(unittest.TestCase):
    def test_spec_defines_both_tier_families(self):
        spec = (REPO / "SPEC.md").read_text(encoding="utf-8")
        for t in ("A0", "A1", "A2", "S0", "S1", "S2", "S3", "S4", "S5"):
            self.assertIn(f"**{t}**", spec)

    def test_no_legacy_T_tiers_anywhere(self):
        pat = re.compile(r"\bT[0-5](-third-party|-self)?\b")
        hits = [f"{p.relative_to(REPO)}:{i}" for p in docs(REPO)
                for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1) if pat.search(line)]
        self.assertEqual(hits, [])

    def test_no_room_approvals(self):
        for p in docs(REPO):
            self.assertNotIn("in the room where the item was brought", p.read_text(encoding="utf-8", errors="replace"), p)

    def test_spec_identical_in_sibling(self):
        sib = sibling_root()
        if sib is None:
            self.skipTest("sibling repo not checked out")
        a = hashlib.sha256((REPO / "SPEC.md").read_bytes()).hexdigest()
        b = hashlib.sha256((sib / "SPEC.md").read_bytes()).hexdigest()
        self.assertEqual(a, b, "SPEC.md differs between repos")


if __name__ == "__main__":
    unittest.main()

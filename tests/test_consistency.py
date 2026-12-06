"""F14: SPEC.md is byte-identical in org-alignment and source-check."""
import hashlib
import os
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SIBLING_NAMES = {"org-alignment": "source-check", "source-check": "org-alignment"}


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


class ConsistencyTests(unittest.TestCase):
    def test_spec_identical_in_sibling(self):
        sib = sibling_root()
        if sib is None:
            self.skipTest("sibling repo not checked out")
        a = hashlib.sha256((REPO / "SPEC.md").read_bytes()).hexdigest()
        b = hashlib.sha256((sib / "SPEC.md").read_bytes()).hexdigest()
        self.assertEqual(a, b, "SPEC.md differs between repos")


if __name__ == "__main__":
    unittest.main()

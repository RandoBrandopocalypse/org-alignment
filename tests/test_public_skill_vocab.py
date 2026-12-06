"""Public skills must not depend on one private agent team's setup.

A skill here may only name agent roles, files, and stores that exist in this
repo or that the README's platform adapter table maps to a generic meaning.
Private team vocabulary (seats, the trainer or enforcement agent, the
payment-block ledger, profile.json, ...) belongs in the owner's private repo.
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PRIVATE_TERMS = [
    r"\bseats\b", r"\bseat's\b", r"\bseat that\b", r"trainer agent", r"enforcement agent", r"payment-block",
    r"CORE pin", r"(?-i:\bPLAYBOOK)", r"profile\.json", r"group\.json", r"store\.db", r"coordinator",
    r"chief[- ]of[- ]staff",
]
# Files provided by the companion org-alignment repo (SPEC.md section 3, the one claims protocol).
COMPANION_FILES = {"claim_lock.py", "claim.sh", "claims.jsonl"}
FILE_WORD = re.compile(r"^[\w<>{}./-]+\.(?:json|jsonl|md|db|sql|txt|yaml|py|sh)$")


def adapter_text():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    m = re.search(r"(?ms)^## Platform adapter\n(.*?)(?=^## |^License|\Z)", readme)
    return m.group(1) if m else ""


def in_adapter(term, adapter):
    return re.search(r"(?<![\w.-])" + re.escape(term) + r"(?![\w-])", adapter, re.I) is not None


def file_words(text):
    for span in re.findall(r"`([^`\n]+)`", text):
        for word in span.split():
            word = word.rstrip(".,;:)")
            if FILE_WORD.match(word):
                yield word


HELPER_DIRS = ("scripts", "references", "schemas", "contracts", "evals", "templates")


def file_exists(skill_dir, name):
    """True if the named path is a real file here. Paths with a <placeholder> inside
    are templates for files created at run time, so they cannot be checked."""
    path = re.sub(r"^<[^>]*>/", "", name)
    if "<" in path:
        return True
    return (skill_dir / path).is_file() or (REPO / path).is_file() \
        or any((REPO / d / path).is_file() for d in HELPER_DIRS)


class PublicSkillVocabulary(unittest.TestCase):
    def test_skills_name_only_public_terms_and_files(self):
        adapter = adapter_text()
        problems = []
        for p in sorted((REPO / "skills").rglob("SKILL.md")):
            rel = p.relative_to(REPO)
            text = p.read_text(encoding="utf-8")
            for pat in PRIVATE_TERMS:
                for m in re.finditer(pat, text, re.I):
                    if not in_adapter(m.group(0), adapter):
                        problems.append(f"{rel}: private term {m.group(0)!r}")
            for name in file_words(text):
                base = Path(name).name
                if name in COMPANION_FILES or base in COMPANION_FILES or file_exists(p.parent, name) \
                        or in_adapter(name, adapter) or in_adapter(base, adapter):
                    continue
                problems.append(f"{rel}: names file {name!r}, which is not in this repo or the adapter table")
        self.assertFalse(
            sorted(set(problems)),
            "Public skills name private team terms or files. Move that skill to the private repo "
            "(RandoBrandopocalypse/GEM private-skills/), make the wording generic, or add the term to the "
            "README's '## Platform adapter' table:\n  " + "\n  ".join(sorted(set(problems))))


if __name__ == "__main__":
    unittest.main()

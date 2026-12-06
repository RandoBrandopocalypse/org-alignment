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
    r"CORE pin", r"(?-i:\bPLAYBOOK)",
    r"profile\.json", r"group\.json", r"store\.db", r"coordinator", r"chief[- ]of[- ]staff",
]
FILE_TOKEN = re.compile(r"`([^`\s<>]+\.(?:json|jsonl|md|db|sql|txt|yaml|py|sh))`")


def adapter_table():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    m = re.search(r"(?ms)^## Platform adapter\n(.*?)(?=^## |\Z)", readme)
    return m.group(1) if m else ""


class PublicSkillVocabulary(unittest.TestCase):
    def test_skills_name_only_public_terms_and_files(self):
        adapter = adapter_table().lower()
        problems = []
        for p in sorted((REPO / "skills").rglob("SKILL.md")):
            rel = p.relative_to(REPO)
            text = p.read_text(encoding="utf-8")
            for pat in PRIVATE_TERMS:
                for m in re.finditer(pat, text, re.I):
                    if m.group(0).lower() not in adapter:
                        problems.append(f"{rel}: private term {m.group(0)!r}")
            for m in FILE_TOKEN.finditer(text):
                name = m.group(1)
                if name.lower() in adapter or (p.parent / name).exists() or (REPO / name).exists() \
                        or any(REPO.rglob(Path(name).name)):
                    continue
                problems.append(f"{rel}: names file {name!r}, which is not in this repo or the adapter table")
        self.assertFalse(
            sorted(set(problems)),
            "Public skills name private team terms or files. Move that skill to the private repo "
            "(RandoBrandopocalypse/GEM private-skills/), make the wording generic, or add the term to the "
            "README's '## Platform adapter' table:\n  " + "\n  ".join(sorted(set(problems))))


if __name__ == "__main__":
    unittest.main()

"""Tests check behavior and structure, not wording.

A test that asserts a sentence appears in a Markdown file passes as long as the
words are there, whether or not anything works. Those tests were removed. This
guard stops them coming back:

1. Only the files in STRUCTURAL may read Markdown files.
2. In those files, no assertion may take a multi-word string literal as the
   thing to find (assertIn / assertNotIn needle, assertRegex / assertNotRegex
   pattern). Check that links resolve, files exist, names match, or copies are
   identical instead.
"""
import ast
import re
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
STRUCTURAL = {"test_docs.py", "test_consistency.py", "test_public_skill_vocab.py"}
NEEDLE_ARG = {"assertIn": 0, "assertNotIn": 0, "assertRegex": 1, "assertNotRegex": 1, "assertEqual": 1}
READS = re.compile(r"\.(read_text|read_bytes)\(|\bopen\(")


def literal_text(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)) + " {}"
    return None


def bound_literals(tree):
    """Names assigned a string literal, or looped over a tuple/list of them."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            t = literal_text(node.value)
            if t is not None:
                out.setdefault(node.targets[0].id, []).append(t)
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and isinstance(node.iter, (ast.Tuple, ast.List)):
            for elt in node.iter.elts:
                t = literal_text(elt)
                if t is not None:
                    out.setdefault(node.target.id, []).append(t)
    return out


def reads_markdown(src, tree):
    docstrings = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    names_md = any(isinstance(n, ast.Constant) and isinstance(n.value, str) and ".md" in n.value and id(n) not in docstrings
                   for n in ast.walk(tree))
    return names_md and READS.search(src) is not None


class NoProseGrepTests(unittest.TestCase):
    def test_no_wording_tests(self):
        problems = []
        for p in sorted(TESTS.glob("test_*.py")):
            if p.name == Path(__file__).name:
                continue
            src = p.read_text(encoding="utf-8")
            tree = ast.parse(src)
            if not reads_markdown(src, tree):
                continue
            if p.name not in STRUCTURAL:
                problems.append(f"tests/{p.name}: reads Markdown but is not a listed structural test")
                continue
            names = bound_literals(tree)
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                    continue
                idx = NEEDLE_ARG.get(node.func.attr)
                if idx is None or len(node.args) <= idx:
                    continue
                arg = node.args[idx]
                texts = [literal_text(arg)] if literal_text(arg) is not None else names.get(getattr(arg, "id", None), [])
                for text in texts:
                    if re.search(r"\s", text.strip()):
                        problems.append(f"tests/{p.name}:{node.lineno}: {node.func.attr} looks for the phrase {text.strip()!r}")
                        break
        self.assertFalse(
            problems,
            "Wording tests are not allowed (see tests/test_no_prose_tests.py). Test behavior, or a structural "
            "fact such as a link resolving, a file existing, or two copies matching:\n  " + "\n  ".join(problems))


if __name__ == "__main__":
    unittest.main()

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
STRUCTURAL = {"test_docs.py", "test_consistency.py", "test_public_skill_vocab.py", "test_python_floor.py"}
NEEDLE_ARGS = {"assertIn": (0,), "assertNotIn": (0,), "assertRegex": (1,), "assertNotRegex": (1,), "assertEqual": (0, 1)}
READS = re.compile(r"\.(read_text|read_bytes)\(|\bopen\(")


def literal_text(node, names=None):
    """The text an assertion argument spells out, or None if it is not text.

    An f-string is rendered with each {name} replaced by the string literal bound
    to that name (or "x" if unknown), so a phrase hidden in a variable or an
    f-string is still seen.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.Constant):
                parts.append(str(v.value))
            elif isinstance(v, ast.FormattedValue) and isinstance(v.value, ast.Name) and names and names.get(v.value.id):
                parts.append(names[v.value.id][0])
            else:
                parts.append("x")
        return "".join(parts)
    return None


def bound_literals(tree):
    """Names assigned a string literal, or looped over a tuple/list of them."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            t = literal_text(node.value, out)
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
                for idx in NEEDLE_ARGS.get(node.func.attr, ()):
                    if len(node.args) <= idx:
                        continue
                    arg = node.args[idx]
                    text = literal_text(arg, names)
                    texts = [text] if text is not None else names.get(getattr(arg, "id", None), [])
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

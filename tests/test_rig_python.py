"""Test that the stimulus code can be read by the older Python on the rig."""

import ast
import unittest
from pathlib import Path

RIG_PYTHON = (3, 8)  # oldest Python of PsychoPy's own installer that is still common
CODE_DIR = Path(__file__).resolve().parents[1] / "visual_stimulation"


class RigPythonTests(unittest.TestCase):
    """Look for notation that only newer versions understand."""

    def test_no_newer_notation(self):
        """Syntax, types such as `int | None` in dataclasses, and `zip(strict=...)`."""
        for path in sorted(CODE_DIR.glob("*.py")):
            with self.subTest(file=path.name):
                tree = ast.parse(path.read_text(encoding="utf-8"), feature_version=RIG_PYTHON)
                nodes = list(ast.walk(tree))
                has_lazy_types = any(isinstance(node, ast.ImportFrom) and node.module == "__future__" for node in nodes)
                types = [node.annotation for node in nodes if isinstance(node, ast.AnnAssign)]
                has_newer_types = any(isinstance(node, (ast.BinOp, ast.Subscript)) for node in types)
                self.assertTrue(has_lazy_types or not has_newer_types, "add `from __future__ import annotations`")
                keywords = [keyword.arg for node in nodes if isinstance(node, ast.Call) for keyword in node.keywords]
                self.assertNotIn("strict", keywords)


if __name__ == "__main__":
    unittest.main()

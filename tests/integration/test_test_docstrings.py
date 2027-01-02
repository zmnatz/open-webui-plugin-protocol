"""What the docstrings of the unit tests say, as docs/testing/writing.md asks ("Describe every test"):
every test of an example says what it checks, and none has the steps that belong to live tests. The
test catalogue on the docs site is built from these docstrings."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "plugins"
TESTS = [
    (path, node)
    for path in sorted(EXAMPLES.glob("*/tests/test_*.py"))
    for node in ast.parse(path.read_text()).body
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
]
FILES = [*sorted((ROOT / "tests").rglob("*.py")), *sorted(EXAMPLES.glob("*/tests/**/*.py"))]


def test_there_are_example_tests_to_check():
    assert len(TESTS) > 50


@pytest.mark.parametrize(
    ("path", "node"), TESTS, ids=[f"{p.parent.parent.name}::{n.name}" for p, n in TESTS]
)
def test_each_example_test_has_a_description(path, node):
    what = ast.get_docstring(node) or ""
    assert what.strip(), f"{path.name}:{node.lineno} {node.name} has no docstring"


@pytest.mark.parametrize("path", FILES, ids=[p.relative_to(ROOT).as_posix() for p in FILES])
def test_no_unit_test_has_steps_to_do_by_hand(path):
    """Such steps belong to live tests only."""
    documented = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, documented):
            assert "By hand:" not in (ast.get_docstring(node) or ""), getattr(node, "name", "")

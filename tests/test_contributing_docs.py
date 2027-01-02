"""docs/contributing.md says what each test file of owpp is for."""

import re
from pathlib import Path

TESTS = Path(__file__).resolve().parent


def test_the_table_of_test_files_is_complete():
    """A new file must not be missing in the table, and a file that is gone must not stay."""
    page = (TESTS.parent / "docs/contributing.md").read_text(encoding="utf-8")
    table = page.split("## What the test files are for")[1].split("\n## ")[0]
    named = re.findall(r"^\| `(\S+\.py)` \|", table, re.M)
    # Both patterns that pytest collects.
    files = {*TESTS.rglob("test_*.py"), *TESTS.rglob("*_test.py")}
    assert sorted(named) == sorted(path.relative_to(TESTS).as_posix() for path in files)

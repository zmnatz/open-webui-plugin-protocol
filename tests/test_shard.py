"""tools/shard.py: CI shares the examples' tests between runners."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TESTS = "import pytest\n\n@pytest.mark.parametrize('n', range(7))\ndef test_owl(n): pass\n"


def run(folder: Path, shard: str, *args) -> subprocess.CompletedProcess:
    (folder / "test_owls.py").write_text(TESTS)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-p", "shard", *args],
        cwd=folder,
        env=os.environ | {"SHARD": shard, "PYTHONPATH": str(ROOT / "tools")},
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("workers", [(), ("-n", "2")])
def test_each_test_is_in_exactly_one_part(tmp_path, workers):
    ran = []
    for shard in ("1/3", "2/3", "3/3"):
        done = run(tmp_path, shard, *workers)
        assert done.returncode == 0, done.stdout + done.stderr
        # xdist prints the result before the name.
        passed = [line for line in done.stdout.splitlines() if "PASSED" in line]
        ran += [int(re.search(r"test_owl\[(\d)\]", line)[1]) for line in passed]
    assert sorted(ran) == list(range(7))


@pytest.mark.parametrize("shard", ["0/3", "4/3", "two", ""])
def test_a_part_that_does_not_exist_fails(tmp_path, shard):
    """Else CI would pass without the tests."""
    done = run(tmp_path, shard)
    assert done.returncode != 0
    assert "it must be like 2/4" in done.stdout + done.stderr

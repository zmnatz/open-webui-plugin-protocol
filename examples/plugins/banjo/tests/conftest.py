"""The fixtures that the tests of Banjo share (banjo_bench.py)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
pytest.register_assert_rewrite("banjo_bench")
from banjo_bench import (  # noqa: E402, F401
    board,
    checkout,
    docker,
    docker_server,
    github,
    github_server,
    portal,
    portal_server,
    prepared_checkout,
    quick_looks,
    reads,
    reviewing,
    terminal,
    triage,
)

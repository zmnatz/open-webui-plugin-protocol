"""A pytest plugin that runs one part of the tests, so that CI can share them between runners.

    SHARD=2/4 PYTHONPATH=tools uv run owpp test --dir examples/plugins banjo -- -p shard -n logical

`2/4` is the second of four parts. Each test is in exactly one part. The parts take every fourth
test, so the cases of one slow test go to different runners.
"""

from __future__ import annotations

import os
import re


def part(shard: str) -> slice:
    """The tests of a part, such as `2/4`, in the list of all tests."""
    found = re.fullmatch(r"(\d+)/(\d+)", shard)
    if not found or not 1 <= int(found[1]) <= int(found[2]):
        raise ValueError(f"SHARD is {shard!r}: it must be like 2/4")
    return slice(int(found[1]) - 1, None, int(found[2]))


def pytest_collection_modifyitems(config, items):
    mine = items[part(os.environ.get("SHARD", "1/1"))]
    kept = set(mine)
    config.hook.pytest_deselected(items=[item for item in items if item not in kept])
    items[:] = mine

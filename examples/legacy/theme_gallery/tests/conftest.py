from pathlib import Path

import pytest

HERE = Path(__file__).parent


def pytest_collection_modifyitems(items):
    """This is a legacy example: its tests stay as an example of how to test such a plugin, and a
    run skips them. Delete this hook to run them. The hook sees every test of the run, so it
    marks only the tests in this folder."""
    skip = pytest.mark.skip(reason="legacy example: its tests are not run")
    for item in items:
        if HERE in item.path.parents:
            item.add_marker(skip)

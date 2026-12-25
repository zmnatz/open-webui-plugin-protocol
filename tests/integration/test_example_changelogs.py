"""An example with a changelog of its own has a dated section for the version it is at, so that a
merge that changes the version can release it (docs/contributing.md#release-an-example)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("example_release", ROOT / "tools/example_release.py")
example_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example_release)

WITH_CHANGELOG = sorted(p.parent.name for p in ROOT.glob("examples/plugins/*/CHANGELOG.md"))


@pytest.mark.parametrize("plugin_id", WITH_CHANGELOG)
def test_the_changelog_has_the_current_version(plugin_id):
    assert example_release.notes(ROOT, plugin_id)

"""tools/example_release.py: the tag and notes of an example plugin that is released on its own."""

from __future__ import annotations

import fnmatch
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("example_release", ROOT / "tools/example_release.py")
example_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example_release)


def write(root, plugin_id, version, changelog=None):
    folder = root / "examples/plugins" / plugin_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.yaml").write_text(
        'protocol: "0.10"\nsource:\n  version: 9.9.9\n'
        f"function:\n  title: My Plugin\n  # a comment\n  version: {version}  # its own\njobs:\n  x: 1\n"
    )
    if changelog:
        (folder / "CHANGELOG.md").write_text(changelog)


def test_the_tag_title_and_notes_come_from_the_plugin(tmp_path):
    write(
        tmp_path,
        "vision",
        "0.5.2",
        "# Log\n\n## 0.5.2 (2026-12-24)\n\n- New ([how](README.md#x)).\n\n## 0.5.1 (2026-12-22)\n\n- Old.\n",
    )
    tag = example_release.tag(tmp_path, "vision")
    assert tag == "examples/vision/v0.5.2"
    assert not fnmatch.fnmatch(tag, "v*")  # that would publish owpp to PyPI
    assert example_release.title(tmp_path, "vision") == "My Plugin 0.5.2"
    assert example_release.notes(tmp_path, "vision") == (
        "- New ([how](https://github.com/zmnatz/open-webui-plugin-protocol/blob/"
        "examples/vision/v0.5.2/examples/plugins/vision/README.md#x)).\n"
    )


@pytest.mark.parametrize("changelog", [None, "## 0.5.2\n\n- Undated.\n", "## 0.5.2 (2026-12-24)\n"])
def test_no_release_without_a_dated_section_with_entries(tmp_path, changelog):
    write(tmp_path, "one", "0.5.2", changelog)
    with pytest.raises(SystemExit, match="one/CHANGELOG.md has no dated"):
        example_release.notes(tmp_path, "one")


@pytest.mark.parametrize("plugin_id", ["missing", "../one", ""])
def test_an_id_that_is_not_an_example_is_refused(tmp_path, plugin_id):
    write(tmp_path, "one", "0.5.2")
    with pytest.raises(SystemExit, match="no example"):
        example_release.tag(tmp_path, plugin_id)


def test_changed_lists_the_examples_whose_version_moved(tmp_path):
    def git(*args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", *identity, *args], cwd=tmp_path, check=True, capture_output=True)

    write(tmp_path, "bumped", "0.1.0")
    write(tmp_path, "same", "0.1.0")
    git("init")
    git("add", ".")
    git("-c", "commit.gpgsign=false", "commit", "-m", "one")
    write(tmp_path, "bumped", "0.1.1")
    write(tmp_path, "new", "0.1.0")
    (tmp_path / "examples/plugins/same/README.md").write_text("changed\n")
    assert example_release.changed(tmp_path, "HEAD") == ["bumped"]

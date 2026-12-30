"""tools/example_versions.py: a release gives each example that it builds differently a new version."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import write_tree

from owpp.versioning import versions_of

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "example_versions", ROOT / "tools/example_versions.py"
)
example_versions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(example_versions)
spec = importlib.util.spec_from_file_location("release", ROOT / "tools/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)

TODAY = "2026-12-28"
FILTER = "class Filter:\n    def inlet(self, body):\n        return body\n"
TOOL = 'class Tools:\n    def hello(self):\n        """Say hello."""\n        return "hello"\n'
PLUGINS = {
    # No library and no runtime: only its own code.
    "plain/plugin.yaml": "function:\n  title: Plain\n  version: 1.0.0\n",
    "plain/function.py": FILTER,
    # Its tool, and the function that installs it, have the runtime.
    "tooled/plugin.yaml": (
        "function:\n  title: Tooled\n  version: 1.0.0\ntool:\n  title: Tooled\n  version: 2.0.0\n"
    ),
    "tooled/tool.py": TOOL,
}


def git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", *identity, *args], cwd=root, check=True, capture_output=True)


def commit(root: Path, tag: str = "") -> None:
    git(root, "add", ".")
    git(root, "commit", "--allow-empty", "-m", "a change")
    if tag:
        git(root, "tag", tag)


def set_owpp_version(root: Path, version: str) -> None:
    (root / "src/owpp/__init__.py").write_text(f'"""owpp."""\n\n__version__ = "{version}"\n')


def change_runtime(root: Path) -> None:
    runtime = root / "src/owpp/runtime/plugin_runtime.py"
    runtime.write_text(runtime.read_text() + "\n_CHANGED = True\n")


def versions(root: Path, plugin_id: str) -> list[str]:
    return [v for _, v in versions_of(root / "examples/plugins", plugin_id)]


@pytest.fixture
def repo(tmp_path):
    """A copy of owpp with two examples, released as 0.4.0, on the branch that releases 0.5.0."""
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(ROOT / "src/owpp", tmp_path / "src/owpp", ignore=ignore)
    (tmp_path / ".gitignore").write_text("__pycache__/\n")
    write_tree(tmp_path / "examples/plugins", PLUGINS)
    set_owpp_version(tmp_path, "0.4.0")
    git(tmp_path, "init")
    commit(tmp_path, "v0.4.0")
    set_owpp_version(tmp_path, "0.5.0")
    return tmp_path


def test_a_new_owpp_version_alone_changes_no_example(repo):
    # Each bundle's guide names the owpp version, but the guide is not code.
    assert example_versions.bump_changed(repo, TODAY) == []
    assert versions(repo, "tooled") == ["1.0.0", "2.0.0"]


def test_only_the_examples_that_owpp_builds_differently_get_a_patch_version(repo):
    change_runtime(repo)
    assert example_versions.bump_changed(repo, TODAY, write=False) == [
        "tooled: function, tool tooled"
    ]
    assert versions(repo, "tooled") == ["1.0.0", "2.0.0"]  # nothing written

    assert example_versions.bump_changed(repo, TODAY) == [
        "tooled: function 1.0.0 -> 1.0.1, tool tooled 2.0.0 -> 2.0.1"
    ]
    assert versions(repo, "tooled") == ["1.0.1", "2.0.1"]
    assert versions(repo, "plain") == ["1.0.0"]
    assert (repo / "examples/plugins/tooled/CHANGELOG.md").read_text() == (
        "# Tooled changelog\n\n## 1.0.1 (2026-12-28)\n\n"
        "- Built with owpp 0.5.0, which changes the code in the bundle.\n"
    )
    assert not (repo / "examples/plugins/plain/CHANGELOG.md").exists()
    assert example_versions.bump_changed(repo, TODAY) == []  # a second run finds nothing


def test_a_version_that_someone_raised_already_stays(repo):
    change_runtime(repo)
    manifest = repo / "examples/plugins/tooled/plugin.yaml"
    manifest.write_text(manifest.read_text().replace("1.0.0", "1.1.0").replace("2.0.0", "2.1.0"))
    assert example_versions.bump_changed(repo, TODAY) == []


def test_the_plugin_gets_a_version_when_only_its_tool_has_a_new_one(repo):
    change_runtime(repo)
    manifest = repo / "examples/plugins/tooled/plugin.yaml"
    manifest.write_text(manifest.read_text().replace("2.0.0", "2.1.0"))
    assert example_versions.bump_changed(repo, TODAY) == ["tooled: function 1.0.0 -> 1.0.1"]


def test_an_example_whose_own_code_changed_gets_a_version_and_a_new_example_does_not(repo):
    (repo / "examples/plugins/plain/function.py").write_text(FILTER + "\nCHANGED = True\n")
    write_tree(
        repo / "examples/plugins",
        {
            "new/plugin.yaml": "function:\n  title: New\n  version: 0.1.0\n",
            "new/function.py": FILTER,
        },
    )
    assert example_versions.bump_changed(repo, TODAY) == ["plain: function 1.0.0 -> 1.0.1"]
    assert versions(repo, "new") == ["0.1.0"]


def test_the_changes_that_waited_ship_with_one_new_version(repo):
    plain = repo / "examples/plugins/plain"
    released = "## 1.0.0 (2026-12-01)\n\nFirst version.\n"
    waiting = "- **A fix.**\n- Another fix.\n"
    changelog = f"# Plain changelog\n\n## Unreleased\n\n{waiting}\n{released}"
    (plain / "CHANGELOG.md").write_text(changelog)
    assert example_versions.bump_changed(repo, TODAY) == []  # its code is the same: it waits on
    assert (plain / "CHANGELOG.md").read_text() == changelog

    (plain / "function.py").write_text(FILTER + "\nCHANGED = True\n")
    assert example_versions.bump_changed(repo, TODAY) == ["plain: function 1.0.0 -> 1.0.1"]
    dated = changelog.replace("## Unreleased", f"## 1.0.1 ({TODAY})")
    assert (plain / "CHANGELOG.md").read_text() == dated
    assert example_versions.bump_changed(repo, TODAY) == []


def test_a_version_set_by_hand_gets_the_changes_that_waited(repo):
    plain = repo / "examples/plugins/plain"
    (plain / "function.py").write_text(FILTER + "\nCHANGED = True\n")
    (plain / "plugin.yaml").write_text(PLUGINS["plain/plugin.yaml"].replace("1.0.0", "1.1.0"))
    (plain / "CHANGELOG.md").write_text("# Plain changelog\n\n## Unreleased\n\n- New.\n")
    assert example_versions.bump_changed(repo, TODAY, write=False) == ["plain: changelog"]
    assert example_versions.bump_changed(repo, TODAY) == ["plain: changelog 1.1.0"]
    assert (plain / "CHANGELOG.md").read_text() == (
        f"# Plain changelog\n\n## 1.1.0 ({TODAY})\n\n- New.\n"
    )
    assert example_versions.bump_changed(repo, TODAY, write=False) == []


def test_an_example_released_on_its_own_is_compared_with_that_release(repo):
    set_owpp_version(repo, "0.4.0")
    manifest = repo / "examples/plugins/tooled/plugin.yaml"
    manifest.write_text(manifest.read_text().replace("1.0.0", "1.0.1").replace("2.0.0", "2.0.1"))
    commit(repo, "examples/tooled/v1.0.1")
    set_owpp_version(repo, "0.5.0")
    assert example_versions.bump_changed(repo, TODAY, write=False) == []
    change_runtime(repo)  # 1.0.1 is published with owpp 0.4.0, so this build needs 1.0.2
    assert example_versions.bump_changed(repo, TODAY, write=False) == [
        "tooled: function, tool tooled"
    ]


def test_it_compares_with_the_latest_release_before_this_one(repo):
    change_runtime(repo)
    set_owpp_version(repo, "0.10.0")
    commit(repo, "v0.10.0")
    set_owpp_version(repo, "0.10.1")
    commit(repo)
    git(repo, "tag", "v0.11.0")  # a later release, for example when this is a hotfix
    assert example_versions.last_release(repo) == "v0.10.0"
    assert example_versions.bump_changed(repo, TODAY) == []


def test_a_version_that_is_released_already_is_refused(repo):
    commit(repo, "v0.5.0")
    with pytest.raises(SystemExit, match="v0.5.0 is released"):
        example_versions.bump_changed(repo, TODAY)


def test_the_check_fails_until_the_versions_are_there(repo, monkeypatch, capsys):
    change_runtime(repo)
    monkeypatch.setattr(example_versions, "ROOT", repo)
    assert example_versions.main(["--check"]) == 1
    assert "tooled: function, tool tooled" in capsys.readouterr().err
    assert example_versions.main([]) == 0
    assert example_versions.main(["--check"]) == 0


def test_preparing_a_release_gives_the_versions_and_prints_only_its_own(repo, monkeypatch, capsys):
    set_owpp_version(repo, "0.4.0")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n- New.\n")
    change_runtime(repo)
    monkeypatch.setattr(release, "ROOT", repo)
    assert release.main(["prepare", "minor", "--date", TODAY]) == 0
    assert versions(repo, "tooled") == ["1.0.1", "2.0.1"]
    out, err = capsys.readouterr()
    assert out == "0.5.0\n"  # the release workflow names the branch after it
    assert "tooled: function 1.0.0 -> 1.0.1" in err

"""examples/gitops: the repository that people copy to install other people's plugins.

CI's `package` job also runs `owpp check` on it, with the real code from git."""

from __future__ import annotations

import importlib.util
import re
import shutil
from pathlib import Path

import yaml
from conftest import fake_sources

from owpp import __version__
from owpp.manifest import plugin_folders, read_manifest
from owpp.sources import SHA40

ROOT = Path(__file__).resolve().parents[2]
GITOPS = ROOT / "examples" / "gitops"
WORKFLOWS = GITOPS / ".github" / "workflows"
PIN = re.compile(r"(?:owpp@|open-webui-plugin-protocol@v)(\d+\.\d+\.\d+)")

spec = importlib.util.spec_from_file_location("release", ROOT / "tools" / "release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def test_each_plugin_is_pinned_and_can_be_upgraded():
    """Each plugin is only a reference to somebody else's code: one commit, and a branch that
    `owpp pull` follows. The folder shows each kind: a whole owpp plugin, a function, and a tool
    with a skill."""
    manifests = {f.name: read_manifest(f) for f in plugin_folders(GITOPS / "plugins")}
    for name, manifest in manifests.items():
        assert SHA40.fullmatch(manifest["source"]["ref"]), name
        assert manifest["source"]["branch"], name
        assert not list((GITOPS / "plugins" / name).rglob("*.py")), name
    assert any(m["source"].get("plugin") for m in manifests.values())
    assert any((m.get("function") or {}).get("file") for m in manifests.values())
    assert any(m.get("tool") and m.get("skills") for m in manifests.values())


def test_pull_moves_the_pins_of_the_plugins(tmp_path):
    """The scheduled workflow has something to move: `owpp pull` accepts each manifest."""
    from owpp.pull import pull_plugin

    plugins = shutil.copytree(GITOPS / "plugins", tmp_path / "plugins")
    for folder in plugin_folders(plugins):
        if read_manifest(folder)["source"].get("plugin"):
            continue  # its files are a whole plugin, which the stand-in git does not have
        sources = fake_sources()
        sources.latest_of = lambda manifest: "b" * 40
        move = pull_plugin(folder, sources)
        assert move.written and not move.error, folder.name
        assert read_manifest(folder)["source"]["ref"] == "b" * 40


def test_every_part_uses_the_same_owpp_and_a_release_moves_it(tmp_path):
    """The two workflows and the sync service pin this version. `tools/release.py` finds them."""
    pinned = {p for p in release.pinned_files(ROOT) if p.is_relative_to(GITOPS)}
    for path in [*WORKFLOWS.glob("*.yml"), GITOPS / "compose.yaml"]:
        assert set(PIN.findall(path.read_text())) == {__version__}, path.name
        assert path in pinned
        assert not PIN.search(release.move_pins(path.read_text(), __version__, "x")), path.name


def test_the_docs_show_the_pull_workflow_as_it_is():
    """docs/commands/pull.md shows the same workflow as the file that people copy."""
    page = (ROOT / "docs" / "commands" / "pull.md").read_text()
    assert f"```yaml\n{(WORKFLOWS / 'pull-plugins.yml').read_text()}```" in page


def test_the_deploys_use_one_marker_that_is_not_the_default():
    """Else a change from one way of deploying to the other leaves functions that no deploy
    prunes, or two repositories with the default marker delete each other's functions."""
    action = yaml.safe_load((WORKFLOWS / "deploy-plugins.yml").read_text())
    [deploy] = [s for s in action["jobs"]["deploy"]["steps"] if "with" in s]
    service = yaml.safe_load((GITOPS / "compose.yaml").read_text())["services"]["owpp-sync"]
    assert deploy["with"]["managed-by"] == service["environment"]["OWPP_MANAGED_BY"]
    assert deploy["with"]["managed-by"].startswith("git:")

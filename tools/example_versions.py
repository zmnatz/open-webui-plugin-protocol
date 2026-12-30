"""Give each example whose build a release changes at least a new patch version.

    uv run python tools/example_versions.py           # on a release/ or hotfix/ branch
    uv run python tools/example_versions.py --check   # only fail if one is missing (CI)

An owpp release can change the bundle of a plugin whose own files did not change. This builds each
example twice, and compares the code: as it was published, with the owpp release before this one,
and as it is now, with this owpp. The comparison is `owpp check --since`'s, so owpp's guide, which
names the owpp version in every bundle, does not count.

The changes of an example wait under `## Unreleased` in its CHANGELOG.md. They get the new version and
the date.

`tools/release.py prepare` does this too. Run it again after a fix on the branch
(docs/contributing.md#releasing). It needs the git tags, and owpp installed from this checkout.
"""

from __future__ import annotations

import argparse
import datetime
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from owpp.bundle import FunctionFile
from owpp.compare import compare
from owpp.manifest import read_manifest
from owpp.sources import upstream_parts
from owpp.versioning import bump, parse_version, tree_at, unbumped

sys.path.insert(0, str(Path(__file__).resolve().parent))
from example_release import EXAMPLES, function_key, tag
from release_notes import package_version

ROOT = Path(__file__).resolve().parent.parent


def git(root: Path, *args: str) -> str | None:
    """What git prints, or None when it fails."""
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    return None if done.returncode else done.stdout


def last_release(root: Path) -> str:
    """The tag of the owpp release before the version that this branch releases."""
    current = package_version(root)
    tags = (git(root, "tag", "--list", "v*") or "").split()
    if f"v{current}" in tags:
        raise SystemExit(f"v{current} is released: run this on a branch that sets a new version")
    versions = {parse_version(t): t for t in tags if parse_version(t)}
    earlier = [v for v in versions if v < parse_version(current)]
    if not earlier:
        raise SystemExit(f"git has no release tag before v{current}: run `git fetch --tags`")
    return versions[max(earlier)]


def published_at(root: Path, plugin_id: str, release: str) -> str | None:
    """The tag that has the example as it was last published: owpp's `release`, or a later release
    of the example on its own. None for one that was never published."""
    name = f"{EXAMPLES}/{plugin_id}/plugin.yaml"
    old = git(root, "show", f"{release}:{name}")
    if old is None:
        return None
    now = (root / name).read_text()
    own = tag(root, plugin_id)
    moved = function_key(old, "version") != function_key(now, "version")
    return own if moved and git(root, "tag", "--list", own) else release


def build(owpp: Path, plugins: Path, plugin_id: str) -> str:
    """The example's bundle, made by the owpp whose `src` folder is `owpp`. A process of its own:
    two versions of owpp cannot be imported into one."""
    done = subprocess.run(
        [sys.executable, "-m", "owpp", "bundle", plugin_id, "--dir", str(plugins)],
        env={**os.environ, "PYTHONPATH": str(owpp), "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
    )
    if done.returncode:
        raise SystemExit(f"{plugin_id} does not build with {owpp}:\n{done.stderr or done.stdout}")
    return done.stdout


def without_new_version(old: str, new: str, plugin_id: str, manifest: dict) -> list[str]:
    """The parts that need a new version: "function", "tool <id>" and "skill <id>". The function's
    version is the plugin's, so it needs one when any part of the build changed."""
    items = unbumped(
        FunctionFile(plugin_id, old), FunctionFile(plugin_id, new), manifest, "the last release"
    )
    parts = [found.id for found in items if found.id != plugin_id]
    function, *rest = compare(old, new).parts
    changed = any(part.status != "unchanged" for part in (function, *rest))
    same = function.old_version == function.new_version
    if changed and same and not upstream_parts(manifest).function:
        parts.insert(0, "function")
    return parts


def date_unreleased(changelog: Path, version: str, today: str, write: bool = True) -> bool:
    """Gives the changes that waited under `## Unreleased` their version. False if there are none."""
    text = changelog.read_text() if changelog.is_file() else ""
    waiting = re.search(r"^## Unreleased[ \t]*\n(?=\s*(?!## )\S)", text, re.M)
    if waiting and write:
        heading = f"## {version} ({today})\n"
        changelog.write_text(text[: waiting.start()] + heading + text[waiting.end() :])
    return bool(waiting)


def bump_changed(root: Path, today: str, write: bool = True) -> list[str]:
    """Gives each changed example its patch versions and a changelog entry, unless `write` is off.
    Returns a line for each: its id and its parts."""
    release = last_release(root)
    plugins = root / EXAMPLES
    note = f"Built with owpp {package_version(root)}, which changes the code in the bundle."
    lines = []
    with tempfile.TemporaryDirectory(prefix="owpp-release-") as work:
        old_owpp = tree_at(root / "src", release, Path(work) / "owpp")
        for path in sorted(plugins.glob("*/plugin.yaml")):
            plugin_id = path.parent.name
            ref = published_at(root, plugin_id, release)
            if ref is None:
                continue  # new since then: any version is a first version
            old_folder = tree_at(path.parent, ref, Path(work) / "examples" / plugin_id)
            old = build(old_owpp, old_folder.parent, plugin_id)
            new = build(root / "src", plugins, plugin_id)
            done = []
            changelog = path.parent / "CHANGELOG.md"
            waiting = date_unreleased(changelog, "", today, write=False)
            for part in without_new_version(old, new, plugin_id, read_manifest(path.parent)):
                kind, _, item = part.partition(" ")
                if write:
                    skill = item if kind == "skill" else None
                    [bumped] = bump(
                        plugins,
                        plugin_id,
                        tool=kind == "tool",
                        skill=skill,
                        message=note,
                        today=today,
                        changelog=not waiting,
                    )
                    done.append(f"{part} {bumped.old} -> {bumped.new}")
                else:
                    done.append(part)
            version = function_key(path.read_text(), "version")
            if waiting and version != function_key(
                (old_folder / "plugin.yaml").read_text(), "version"
            ):
                date_unreleased(changelog, version, today, write)
                if not any(line.startswith("function") for line in done):  # set by hand
                    done.append(f"changelog {version}" if write else "changelog")
            if done:
                lines.append(f"{plugin_id}: {', '.join(done)}")
    return lines


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="example_versions.py")
    parser.add_argument(
        "--check", action="store_true", help="change nothing, fail if one is missing"
    )
    args = parser.parse_args(argv)
    lines = bump_changed(ROOT, datetime.date.today().isoformat(), write=not args.check)
    if args.check and lines:
        print(
            "This release changes these examples, but not their version or their changelog. Run "
            "`uv run python tools/example_versions.py`, and commit the result:",
            file=sys.stderr,
        )
    for line in lines:
        print(line, file=sys.stderr)
    return 1 if args.check and lines else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

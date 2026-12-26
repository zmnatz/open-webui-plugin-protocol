"""Release one example plugin without releasing owpp (docs/contributing.md#release-an-example).

    python tools/example_release.py changed <commit>   # the ids whose version changed since, as JSON
    python tools/example_release.py tag mcpo_sync      # examples/mcpo_sync/v0.5.2
    python tools/example_release.py title mcpo_sync    # mcpo Sync 0.5.2
    python tools/example_release.py notes mcpo_sync    # its changelog section for that version

`notes` fails, so the release is not made, when the plugin's CHANGELOG.md has no dated section for
its version. The tag never starts with `v`: a `v*` tag publishes owpp itself.

`.github/workflows/example-release.yml` runs this.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_notes import section

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = "examples/plugins"


def function_key(manifest: str, key: str) -> str:
    """`function: <key>:` of a plugin.yaml, or "". CI runs this without a YAML library."""
    block = re.search(r"^function:[^\n]*\n((?:[ \t]+[^\n]*\n|[ \t]*\n|#[^\n]*\n)*)", manifest, re.M)
    found = block and re.search(rf"^  {key}:[ \t]*([^#\n]+)", block.group(1), re.M)
    return found.group(1).strip().strip("\"'") if found else ""


def manifest(root: Path, plugin_id: str) -> str:
    path = root / EXAMPLES / plugin_id / "plugin.yaml"
    if not re.fullmatch(r"[a-z0-9_]+", plugin_id) or not path.is_file():
        raise SystemExit(f"no example {plugin_id!r} in {EXAMPLES}/")
    return path.read_text()


def version(root: Path, plugin_id: str) -> str:
    found = function_key(manifest(root, plugin_id), "version")
    if not re.fullmatch(r"\d+\.\d+\.\d+", found):
        raise SystemExit(f"{plugin_id}'s version is {found!r}, not a number such as 1.2.3")
    return found


def tag(root: Path, plugin_id: str) -> str:
    return f"examples/{plugin_id}/v{version(root, plugin_id)}"


def title(root: Path, plugin_id: str) -> str:
    name = function_key(manifest(root, plugin_id), "title") or plugin_id
    return f"{name} {version(root, plugin_id)}"


def notes(root: Path, plugin_id: str) -> str:
    folder = f"{EXAMPLES}/{plugin_id}"
    changelog = root / folder / "CHANGELOG.md"
    return section(
        changelog.read_text() if changelog.is_file() else "",
        version(root, plugin_id),
        f"{tag(root, plugin_id)}/{folder}",
        name=f"{folder}/CHANGELOG.md",
    )


def changed(root: Path, before: str) -> list[str]:
    """The examples whose version is not what it was at `before`. A new example is not one: it
    ships with owpp's next release, or when the workflow is run by hand for it."""
    ids = []
    for path in sorted((root / EXAMPLES).glob("*/plugin.yaml")):
        name = path.relative_to(root).as_posix()
        old = subprocess.run(
            ["git", "show", f"{before}:{name}"], cwd=root, capture_output=True, text=True
        )
        if old.returncode == 0 and function_key(old.stdout, "version") != function_key(
            path.read_text(), "version"
        ):
            ids.append(path.parent.name)
    return ids


def main(argv: list[str]) -> int:
    commands = {"tag": tag, "title": title, "notes": notes}
    if len(argv) != 2 or argv[0] not in (*commands, "changed"):
        raise SystemExit("usage: example_release.py changed <commit> | tag|title|notes <id>")
    if argv[0] == "changed":
        subprocess.run(["git", "cat-file", "-e", f"{argv[1]}^{{commit}}"], cwd=ROOT, check=True)
        print(json.dumps(changed(ROOT, argv[1])))
    else:
        print(commands[argv[0]](ROOT, argv[1]).rstrip("\n"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

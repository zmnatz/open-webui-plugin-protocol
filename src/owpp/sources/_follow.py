"""What a plugin follows (see GLOSSARY.md): the one rule that reads `branch:`, `tag:`, `track:`
and `follow:` in a `source:`. It reads the manifest alone, so manifest validation uses it without git."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..errors import OwppError
from ..manifest import text_of
from ..protocol import parse

# A branch or tag a plugin follows (`source: branch:` or `tag:`), as git allows it, never an option.
TRACK = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*")


@dataclass(frozen=True)
class Follow:
    """What `owpp pull` moves a pin to the latest commit of.

    `ref` is what to look up: `refs/heads/<branch>`, `refs/tags/<tag>`, `HEAD` (the default
    branch), or a 0.2 `track:` name (a branch or a tag: git decides). It is None for a plugin that
    follows nothing. `label` is how the reports say it. `key` is the `source:` key that names it
    ("branch", "tag", "track", or "" for none), and `name` its value."""

    ref: str | None
    label: str
    key: str = ""
    name: str = ""


DEFAULT_BRANCH = Follow("HEAD", "the default branch")
NOTHING = Follow(None, "nothing")


def named(key: str, name: str) -> Follow:
    """What a plugin follows when its `source:` has `key: name` (key: branch, tag or track)."""
    if key == "branch":
        return Follow(f"refs/heads/{name}", f"branch {name}", key, name)
    if key == "tag":
        return Follow(f"refs/tags/{name}", f"tag {name}", key, name)
    return Follow(name, name, key, name)


def _version(protocol: str) -> tuple[int, ...]:
    return tuple(int(n) for n in protocol.split("."))


def follow_of(manifest: dict) -> Follow:
    """What the plugin of `manifest` follows. A manifest without a `source:`, or with
    `follow: false` in it, follows nothing.

    Refuses a `source:` that says it two ways, or names something git would not take. The
    messages start at `source`: manifest validation puts the path of plugin.yaml before them."""
    source = manifest.get("source")
    if not isinstance(source, dict):
        return NOTHING
    branch, tag, track = (text_of(source.get(k)) for k in ("branch", "tag", "track"))
    if "follow" in source:
        if source["follow"] is not False:
            raise OwppError(
                "source.follow takes only `false` (leave it out to follow a branch, a tag or "
                "the default branch)"
            )
        if branch or tag or "track" in source:
            raise OwppError(
                "source: `follow: false` and `branch:`/`tag:`/`track:` cannot be used together"
            )
        return NOTHING
    if "track" in source:
        if _version(parse(manifest.get("protocol"))) >= (0, 3):
            raise OwppError(
                "source.track is gone in protocol 0.3: it is `branch:` or `tag:` now "
                "(`owpp migrate` rewrites it)"
            )
        if branch or tag:
            raise OwppError("source: `track:` and `branch:`/`tag:` cannot be used together")
    if branch and tag:
        raise OwppError("source: follow a `branch:` or a `tag:`, not both")
    key, name = next(
        ((k, v) for k, v in (("branch", branch), ("tag", tag), ("track", track)) if v), ("", "")
    )
    if not key:
        return DEFAULT_BRANCH
    if not TRACK.fullmatch(name):
        raise OwppError(f"source.{key} must be a branch or tag name")
    return named(key, name)

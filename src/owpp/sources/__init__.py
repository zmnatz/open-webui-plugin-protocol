"""Files a plugin takes from a git repo (`source:` in plugin.yaml), pinned to a commit.

`Sources` is what one run reads git through; `Sources.resolve(folder)` gives a
`ResolvedPlugin`: the folder to bundle, its manifest, its files and the commits they are
pinned to. `follow_of(manifest)` says what a plugin follows, `Sources.latest_of` the
commit that points at now, and `Sources.pin_of` turns a name into a pin. See GLOSSARY.md."""

from ._follow import DEFAULT_BRANCH, TRACK, Follow, follow_of
from ._git import GIT_URL, SHA40
from ._resolve import ResolvedPlugin, Sources, UpstreamParts, source_label, upstream_parts
from ._upstream import is_plugin_source

__all__ = [
    "DEFAULT_BRANCH",
    "GIT_URL",
    "Follow",
    "SHA40",
    "TRACK",
    "ResolvedPlugin",
    "Sources",
    "UpstreamParts",
    "follow_of",
    "is_plugin_source",
    "source_label",
    "upstream_parts",
]

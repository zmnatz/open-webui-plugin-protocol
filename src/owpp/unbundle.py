"""The reverse of bundling, for `owpp import`: a function's code with what owpp (or the Shared
Assets Protocol) put into it taken back out.

- **owpp's libraries**, which `link` puts right after the docstring header, one after the other,
  each ending in its `# end ... library` line: each becomes a name in `include:`, and the data
  it carries becomes the file or key it was made from (templates/, static/, assets/,
  config.yaml, `jobs:`). A block is taken only where `link` puts it, and only when it starts as
  owpp's copy does, so a block from an older owpp is recognised too.
- **The plugin runtime**, which the bundler appends to a function with a tool, skills,
  artifacts, prompts or models: it goes, and what its data holds comes back.
- **The Shared Assets Protocol's blocks** (live_reload, shared_assets) anywhere in the code, but
  only when they are byte-identical to owpp's copy, as the protocol requires: they become
  `include:` too. A different copy is the plugin's own code, and stays.

What is left is the plugin's own code. Nothing else is changed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .embedding import RESOURCE_KINDS, runtime_data, runtime_start
from .layout import ADD_BASES, data_line, read_data, take_blocks
from .libraries import (
    BY_NAME,
    LIBRARIES,
    VENDORED,
    Library,
    _text,
    held_by,
    to_include,
)

# What the protocol says to copy: its blocks from their first banner line to their end line.
_BANNER = re.compile(r"^# =+\n", re.M)


@dataclass
class Unbundled:
    """A function's own code, and what was taken out of it."""

    code: str
    include: list[str] = field(default_factory=list)
    # Each library's data: {library name: data}, for those that carry some.
    data: dict[str, Any] = field(default_factory=dict)
    tools: list[dict] = field(default_factory=list)
    skills: list[dict] = field(default_factory=list)
    found: list[str] = field(default_factory=list)  # every library taken out, in order
    artifacts: list[dict] = field(default_factory=list)
    prompts: list[dict] = field(default_factory=list)
    models: list[dict] = field(default_factory=list)


def _lines(lib: Library, n: int = 3) -> str:
    return "".join(_text(lib).splitlines(keepends=True)[:n])


def _data(lib: Library, block: str) -> Any:
    """The data `fill` put into a library's block, or None when it has none."""
    line = data_line(_text(lib), lib.placeholder) if lib.placeholder else None
    m = line.search(block) if line else None
    return read_data(m) if m else None


def _protocol_body(lib: Library) -> str:
    """A vendored block as the protocol says to copy it: from its first banner to its end."""
    text = _text(lib)
    m = _BANNER.search(text)
    return text[m.start() :] if m else text


def _restore_bases(code: str) -> str:
    """`code` with each plain `class Event:` declared with its bases again (bundle.py)."""
    for name in ("Pipe", "Filter", "Action", "Event"):
        statement = re.escape(ADD_BASES.format(name=name, bases="\0"))
        statement = statement.replace(re.escape("\0"), "(.*?)")
        added = re.search(rf"\n\n\n{statement}(?=\n|$)", code, re.DOTALL)
        if added:
            code = code[: added.start()] + code[added.end() :]
            head = f"class {name}({added[1]}):"
            code = re.sub(rf"^class {name}:", head.replace("\\", r"\\"), code, count=1, flags=re.M)
    return code


def unbundle(content: str) -> Unbundled:
    """`content` without owpp's libraries and runtime, and the protocol's byte-identical blocks
    (see the module's docstring)."""
    code, held = content, {kind: [] for kind in RESOURCE_KINDS}
    at = runtime_start(code)
    if at >= 0:
        held = runtime_data(code[at:])
        code = code[:at]
    code = _restore_bases(code)
    found: list[str] = []
    data: dict[str, Any] = {}
    # A library's block is known by its first lines and its end line.
    blocks, code = take_blocks(code, [(_lines(lib), lib.end) for lib in LIBRARIES])
    for i, block in blocks:
        lib = LIBRARIES[i]
        found.append(lib.name)
        if (value := _data(lib, block)) is not None:
            data[lib.name] = value
    for name in VENDORED:
        lib = BY_NAME[name]
        body = _protocol_body(lib)
        if name not in found and code.count(body) == 1:
            code = code.replace(body, "")
            found.append(name)
    found = [lib.name for lib in LIBRARIES if lib.name in found]
    return Unbundled(code, to_include(found, held_by(data)), data, found=found, **held)

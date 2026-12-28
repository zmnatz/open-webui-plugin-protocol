"""The runtime embedded in a bundle, and the only place that knows its format.

The bundler appends runtime/plugin_runtime.py to a function (and to each tool it embeds), with
the bundle's data as a JSON string literal in the line that loads it. The banner the runtime
starts with and that data line are both taken from the runtime's source, so they cannot differ
from what is written.
"""

from __future__ import annotations

import re
from functools import cache

from .flatten import strip_relative_imports
from .layout import add_blocks, data_line, fill, json_literal, read_data
from .libraries import RUNTIME_FILE, always_text
from .manifest import read_text

_PLACEHOLDER = "__PLUGIN_DATA__"

# What a plugin can install beside its function, in the order the runtime does.
RESOURCE_KINDS = ("tools", "skills", "artifacts", "prompts", "models")


@cache
def _source() -> str:
    """The runtime without its relative imports: a bundle has those names already."""
    return strip_relative_imports(read_text(RUNTIME_FILE), "runtime/plugin_runtime.py")


@cache
def _banner() -> str:
    """The runtime's source up to the end of its first line that is not blank."""
    return re.match(r"\n*.*\n", _source()).group()


@cache
def _data_line() -> re.Pattern:
    """The runtime's line that loads its data, as it is in a bundle."""
    return data_line(read_text(RUNTIME_FILE), _PLACEHOLDER)


def _find_data(content: str) -> re.Match | None:
    """The data line of the runtime appended to `content`: the last one, since a line like it in
    the plugin's own code comes before. The banner is not needed, so a bundle another owpp made
    is read even if its banner differs."""
    found = list(_data_line().finditer(content))
    return found[-1] if found else None


def embed_runtime(code: str, data: dict) -> str:
    """`code` with the runtime appended, carrying `data`: {kind: [...]} for each of
    RESOURCE_KINDS.
    The runtime also gets the always-on libraries, even code bundled without any."""
    base = always_text()
    if base and "# end plugin identity library" not in code:
        code = add_blocks(code, [base])
    return code + fill(_source(), _PLACEHOLDER, json_literal(data))


def runtime_data(content: str | None) -> dict:
    """What a bundle's runtime holds: {kind: [...]} for each of RESOURCE_KINDS, empty for code
    with no runtime."""
    m = _find_data(content or "")
    data = read_data(m) if m else {}
    return {kind: data.get(kind, []) for kind in RESOURCE_KINDS}


def without_runtime_data(content: str) -> str:
    """`content` with its runtime's data line left empty, to compare the code around it."""
    m = _find_data(content)
    return content[: m.start()] + content[m.end() :] if m else content


def runtime_text_start(content: str) -> int:
    """The index where the runtime that ends `content` starts, when it is exactly this owpp's
    whatever data it carries, else -1."""
    m = _find_data(content)
    if not m:
        return -1
    text = fill(_source(), _PLACEHOLDER, m.group(1))
    return len(content) - len(text) if content.endswith(text) else -1


def runtime_start(content: str) -> int:
    """The index where the runtime appended to `content` starts, or -1 when it has none."""
    return content.find(_banner())

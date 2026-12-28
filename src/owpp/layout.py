"""The text layout of a bundle, written and read in one place.

- **The header** is the docstring a bundle starts with. `from __future__` lines come right after
  it, then each library's **block**: a newline and the library's text, up to its end line.
- **The guide** is the block of comments between the header and those lines, from GUIDE_START to
  GUIDE_END (owpp.guide writes it). It is added last, and read past first.
- **A label** is the comment line above each of the plugin's own files.
- **A data line** is the line of a block, or of the runtime, that loads what the bundle carries,
  as a string literal holding JSON. The file it comes from gives the literal's place with a
  placeholder, so that what is written and what is read cannot differ.

The bundler writes these (owpp.libraries, owpp.embedding); Unbundling and the comparison read them.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

# The docstring a bundle starts with, up to the end of its line.
HEADER = re.compile(r'\s*"""[\s\S]*?"""\n')

_FUTURE = r"from __future__ import [^\n]+\n"
_FUTURES = re.compile(f"(?:{_FUTURE})*")
_FUTURE_LINE = re.compile(f"^{_FUTURE}", re.MULTILINE)
# A string literal as json_literal writes it (one line), as a regex group.
_LITERAL = r'("(?:[^"\\\n]|\\.)*")'


# ---- the guide ----------------------------------------------------------------------

GUIDE_START = "# ============ HOW TO READ AND CHECK THIS FILE (written by owpp) ============\n"
GUIDE_END = "# ============ end of owpp's guide ============\n"
_COMMENTS = re.compile(r"(?:#[^\r\n]*\n)*")


def split_guide(code: str) -> tuple[str, str, str]:
    """`code` as (its header, its guide, the rest). The header and the guide are "" when it has
    none. A guide of an upstream function, not written by owpp, is a part of the rest. An owpp
    bundle used as upstream code has its own guide below the one it was given: both are taken."""
    header = HEADER.match(code)
    at = start = header.end() if header else 0
    while code.startswith(GUIDE_START, at):
        guide = _COMMENTS.match(code, at).group()
        end = guide.find("\n" + GUIDE_END)
        if end < 0:  # code between the two lines: not a guide, and never skipped
            break
        at += end + 1 + len(GUIDE_END)
    return code[:start], code[start:at], code[at:]


def without_guide(code: str) -> str:
    """`code` as it is without owpp's guide."""
    header, _, rest = split_guide(code)
    return header + rest


# ---- labels -------------------------------------------------------------------------

_LABEL = r"# ---- ((?:function|tool|shared|(?:shared|events)/\w+)\.py) ----\n"
LABEL = re.compile(f"^{_LABEL}", re.MULTILINE)
_LABELLED = re.compile(rf"(?:{_FUTURE}|\s)*{_LABEL}")
_ONLY_LABEL = re.compile(rf"((?:{_FUTURE})*)\n?# ---- (?:function|tool)\.py ----\n")


def add_label(file: str, code: str) -> str:
    """`code`, the text of `file`, below its label. A file that starts with one already
    (`owpp import` writes several files into one) keeps it."""
    return code if _LABELLED.match(code) else f"\n# ---- {file} ----\n{code}"


def take_label(code: str) -> str:
    """`code` without the label of function.py or tool.py right after its header, when that is
    its only file: the reverse of add_label. With more files, the labels tell them apart."""
    header = HEADER.match(code)
    at = header.end() if header else 0
    only = _ONLY_LABEL.match(code, at)
    return code[:at] + only.group(1) + code[only.end() :] if only else code


# ---- blocks -------------------------------------------------------------------------


def hoist_future(code: str) -> tuple[str, str]:
    """`from __future__ import ...` must be the first statement after the docstring, so
    when code is put in front of a file that has one, the line moves to the top. Returns the
    lines, each once, and the code without them."""
    lines: list[str] = []

    def take(m: re.Match) -> str:
        if m.group(0) not in lines:
            lines.append(m.group(0))
        return ""

    rest = _FUTURE_LINE.sub(take, code)
    return "".join(lines), rest


def add_blocks(code: str, texts: Sequence[str]) -> str:
    """`code` with a block for each of `texts` after its header. Code with no header (an upstream
    function that is used as it is) gets them in front."""
    if not texts:
        return code
    header = HEADER.match(code)
    futures, rest = hoist_future(code[header.end() :] if header else code)
    if not header:
        return futures + "".join(text + "\n" for text in texts) + rest
    return header.group() + futures + "".join("\n" + text for text in texts) + rest


def block_text(text: str) -> str:
    """The block add_blocks writes for a library's `text`."""
    return "\n" + text


def header_end(code: str) -> int:
    """The index after the header and its `from __future__` lines: where the blocks start."""
    header = HEADER.match(code)
    return _FUTURES.match(code, header.end() if header else 0).end()


def take_blocks(code: str, kinds: Sequence[tuple[str, str]]) -> tuple[list[tuple[int, str]], str]:
    """The blocks add_blocks put in `code`, and the code without them. `kinds` are the blocks
    there can be, in the order they are written: (the first lines of one, its end line). Each
    block found is (its index in `kinds`, its text with the newline before it).

    A block is taken only where add_blocks puts it, and by how it starts and ends, so one whose
    middle another owpp wrote differently is found too."""
    header = HEADER.match(code)
    if not header:
        return [], code
    start = _FUTURES.match(code, header.end()).end()
    found: list[tuple[int, str]] = []
    at, next_kind = start, 0
    while True:
        for i in range(next_kind, len(kinds)):
            first, end_line = kinds[i]
            if not code.startswith("\n" + first, at):
                continue
            end = _after_line(code, end_line, at)
            block = code[at:end] if end > 0 else ""
            # A block that holds another's end line is not one block.
            if block and not any(other in block for j, (_, other) in enumerate(kinds) if j != i):
                found.append((i, block))
                at, next_kind = end, i + 1
                break
        else:
            return found, code[:start] + code[at:]


def _after_line(code: str, marker: str, start: int) -> int:
    """The index after the line holding `marker` at or past `start`, or -1."""
    at = code.find(marker, start)
    if at < 0:
        return -1
    newline = code.find("\n", at)
    return len(code) if newline < 0 else newline + 1


# ---- data lines ---------------------------------------------------------------------


def json_literal(data: Any) -> str:
    """`data` as a Python string literal holding its JSON (compact, non-ASCII kept)."""
    inner = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return json.dumps(inner, ensure_ascii=False)


def fill(text: str, placeholder: str, literal: str) -> str:
    """`text` with its data placeholder filled. The file gives the placeholder a default on a
    line of its own (`__X_DATA__ = '{}'`), so it can be imported; the bundle has the data instead:
    that line goes and the placeholder's use gets the literal."""
    text = re.sub(rf"^{placeholder} = .*\n", "", text, count=1, flags=re.MULTILINE)
    return text.replace(placeholder, literal, 1)


def data_line(source: str, placeholder: str) -> re.Pattern | None:
    """The data line fill() makes of `source`, matching its literal in a bundle; None when
    `source` never uses the placeholder."""
    use = next(
        (
            line
            for line in source.splitlines()
            if placeholder in line and not line.startswith(f"{placeholder} =")
        ),
        None,
    )
    if use is None:
        return None
    before, _, after = use.partition(placeholder)
    return re.compile(f"^{re.escape(before)}{_LITERAL}{re.escape(after)}$", re.MULTILINE)


def read_data(match: re.Match) -> Any:
    """The data in a data line that data_line() matched."""
    return json.loads(json.loads(match.group(1)))


# A function class with bases, and the statement the bundle gives it its bases with, so that it
# can be declared as a plain `class Event:` (bundle.py writes them, unbundle.py reverses them).
CLASS_WITH_BASES = re.compile(r"class \w+\((.*?)\):", re.DOTALL)
ADD_BASES = 'owpp_declared = {name}\n{name} = type("{name}", (owpp_declared, {bases}), {{}})'

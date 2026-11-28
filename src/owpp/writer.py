"""Writing a new plugin folder, for `owpp create` and `owpp import`: the one layout of a new
plugin.yaml, and the one place its files are written.

A `Manifest` is plugin.yaml's keys in the order the caller gives them, so each caller keeps its own
order, comments and quoting: `scalar` for a header value, `flow` for a value on one line.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .bundle import VALID_ID
from .errors import OwppError
from .manifest import parse_yaml
from .protocol import VERSION as PROTOCOL_VERSION

# 0.1.0: text to YAML, although it is made of what numbers are made of.
_VERSION = re.compile(r"\d+\.\d+\.\d+")


@dataclass(frozen=True)
class Key:
    """`name: value`. Text is written as it is (the caller quotes it), and a list as `[a, b]`."""

    name: str
    value: str | Sequence[str]
    comment: str = ""  # after the value, on its line


@dataclass(frozen=True)
class Comment:
    """A line that is only a comment."""

    text: str


@dataclass(frozen=True)
class Section:
    """`name:` with its own keys, indented under it."""

    name: str
    entries: Sequence[Entry]


Entry = Key | Comment | Section


@dataclass(frozen=True)
class Manifest:
    """A new plugin.yaml: the comment it starts with, then `protocol:` and the entries."""

    comment: str
    entries: Sequence[Entry]

    def text(self) -> str:
        entries = [Key("protocol", f'"{PROTOCOL_VERSION}"'), *self.entries]
        return "\n".join([f"# {self.comment}", *_lines(entries, "")]) + "\n"


def _lines(entries: Sequence[Entry], indent: str) -> list[str]:
    out: list[str] = []
    for entry in entries:
        if isinstance(entry, Comment):
            out.append(f"{indent}# {entry.text}")
        elif isinstance(entry, Section):
            out += [f"{indent}{entry.name}:", *_lines(entry.entries, indent + "  ")]
        else:
            value = entry.value
            if not isinstance(value, str):
                value = f"[{', '.join(value)}]"
            comment = f" # {entry.comment}" if entry.comment else ""
            out.append(f"{indent}{entry.name}: {value}{comment}")
    return out


def scalar(value: str) -> str:
    """A header value: plain text, unless YAML would read it as something else."""
    plain = re.fullmatch(r"[A-Za-z0-9][^#:{}\[\],&*!|>'\"%@`]*", value) and not value.endswith(" ")
    looks_typed = value.lower() in ("true", "false", "null", "~") or re.fullmatch(
        r"[-+0-9.eExXoO_]+", value
    )
    if _VERSION.fullmatch(value):
        looks_typed = False
    return value if plain and not looks_typed else json.dumps(value, ensure_ascii=False)


def flow(value: Any) -> str:
    """A value on one line of plugin.yaml: JSON, which YAML reads as it is."""
    return json.dumps(value, ensure_ascii=False)


def ref_name(name: str) -> str:
    """A branch or tag: plain, unless a YAML reader would not read it back as this text (`1.10`,
    `on`, `null`). owpp reads it as written either way; an older owpp and other tools do not."""
    written = scalar(name)
    if written != name:
        return written
    readers = (parse_yaml, yaml.safe_load)  # owpp's YAML, and YAML 1.1
    return name if all(read(name) == name for read in readers) else flow(name)


def check_id(plugin_id: str) -> str:
    """`plugin_id`, refused when it cannot be a plugin's id."""
    if not VALID_ID.fullmatch(plugin_id):
        raise OwppError(
            f'"{plugin_id}" is not a valid id: lowercase letters, digits and _ (no hyphens)'
        )
    return plugin_id


def write_folder(folder: Path, files: dict[str, str | bytes]) -> Path:
    """Write a new plugin folder, {path in it: content}. Refuses a folder that exists."""
    if folder.exists():
        raise OwppError(f"{folder} already exists")
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return folder

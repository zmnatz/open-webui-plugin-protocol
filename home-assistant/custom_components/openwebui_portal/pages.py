"""HTML sent to Portal. Live values arrive separately, as portal.data."""

from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path
from typing import Any

_ASSETS = Path(__file__).parent / "pages"
_HEAD = re.compile(r"<head\b[^>]*>", re.IGNORECASE)
_DOCTYPE = re.compile(r"\s*<!doctype[^>]*>", re.IGNORECASE)

_cache: dict[str, str] = {}


def load() -> None:
    """Read the page files. Does blocking I/O."""
    for path in _ASSETS.iterdir():
        _cache[path.name] = path.read_text(encoding="utf-8")


def custom_page(html: str) -> str:
    """Add the live value helper to a page, before any of its own scripts."""
    runtime = f"<script>{_cache['runtime.js']}</script>"
    if match := _HEAD.search(html) or _DOCTYPE.match(html):
        return html[: match.end()] + runtime + html[match.end() :]
    return runtime + html


def tile_page(title: str, tiles: list[str], note: str | None, clock: bool) -> str:
    """Return the built-in layout, one tile per entity."""
    config: dict[str, Any] = {
        "title": title,
        "tiles": tiles,
        "note": note,
        "clock": clock,
    }
    encoded = json.dumps(config).replace("<", "\\u003c")
    return custom_page(_cache["tiles.html"].replace("__CONFIG__", encoded))


def message_overlay(message: str, title: str | None = None) -> str:
    """Return a banner for a short message."""
    heading = f"<b>{escape(title)}</b><br>" if title else ""
    return (
        "<style>body{margin:0;font-family:system-ui,sans-serif}</style>"
        '<div style="position:fixed;top:4vh;left:5vw;right:5vw;padding:3vh 4vw;'
        "border-radius:24px;background:#1c1f26f2;color:#fff;text-align:center;"
        "font-size:clamp(24px,5vmin,72px);line-height:1.3;overflow-wrap:anywhere;"
        'box-shadow:0 12px 48px #0009">'
        f"{heading}{escape(message)}</div>"
    )

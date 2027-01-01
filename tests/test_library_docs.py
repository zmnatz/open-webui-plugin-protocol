"""Every built-in library is in docs/libraries.md."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_every_built_in_library_is_documented():
    doc = (ROOT / "docs" / "libraries.md").read_text()
    for lib in (
        "core",
        "routes",
        "jobs",
        "chat_data",
        "static",
        "templates",
        "shared_assets",
        "live_reload",
    ):
        assert f"`{lib}`" in doc or f"## {lib}" in doc, lib

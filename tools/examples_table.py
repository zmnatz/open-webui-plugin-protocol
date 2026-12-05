"""The table of the example plugins: `owpp version --markdown` over examples/plugins.

    uv run python tools/examples_table.py            # write it into README.md
    uv run python tools/examples_table.py --check    # fail if README.md's table is out of date (CI)

README.md holds the table between the two marker comments below, because GitHub shows that file
as it is. The documentation site gets the same table from `table()` when tools/build_docs.py
builds it (docs/README.md, at `SITE_MARKER`), so the site's copy cannot drift.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from owpp.manifest import plugin_folders
from owpp.versioning import versions_table

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples" / "plugins"
README = ROOT / "README.md"
START = "<!-- examples-table:start (tools/examples_table.py) -->"
END = "<!-- examples-table:end -->"
SITE_MARKER = "<!-- examples table -->"


def table() -> str:
    """The Markdown table of every example plugin, as `owpp version --markdown` prints it."""
    ids = [f.name for f in plugin_folders(EXAMPLES)] + sorted(p.stem for p in EXAMPLES.glob("*.py"))
    return "\n".join(versions_table(EXAMPLES, ids))


def fill(text: str) -> str:
    """`text` with the table between its markers made current."""
    start, end = text.find(START), text.find(END)
    if start < 0 or end < start:
        raise SystemExit(f"{README.name} has no {START} ... {END} markers")
    return f"{text[: start + len(START)]}\n\n{table()}\n\n{text[end:]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="fail if README.md is out of date")
    args = parser.parse_args(argv)
    current = README.read_text()
    new = fill(current)
    if args.check:
        if new != current:
            print(
                "README.md's examples table is out of date: run "
                "`uv run python tools/examples_table.py` and commit README.md",
                file=sys.stderr,
            )
            return 1
        return 0
    README.write_text(new)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

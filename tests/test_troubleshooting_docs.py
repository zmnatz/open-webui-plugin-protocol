"""Every message that docs/troubleshooting.md quotes is still one that owpp prints.

A quote is a line of a code block with no language, or inline code with two or more spaces that is
not a command. It is cut where the page shows a value (`<id>`, an example, or what git or
Open-WebUI says) and where owpp joins two strings. Each piece must be text of one string in
src/owpp: a docstring or a comment does not count. Not checked: the order of the pieces, text that
the source adds before or after a piece, an inline quote of one or two words, and the words that
start a line (`error:`, `FAIL`, `warn`)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "docs" / "troubleshooting.md").read_text(encoding="utf-8")

# Inline code that has the shape of a quote, but is not owpp's: git says it.
NOT_OWPP = {"could not resolve host", "not our ref"}
COMMANDS = ("git ", "owpp ")

# What a quote shows in place of a value. These are cut out, and not checked.
VALUES = [
    r"`<id>`",  # one of a list of plugin ids
    r"<folder>/function\.py:<line>",
    r"<project>/\.owpp",
    r"<path>/",
    r"<id> \(function \S+ -> \S+\)",  # one of the list of older versions
    r"HTTP <status>: <reason>",  # Open-WebUI's answer to a sign-in
    r"<[^<>]*>",  # any other placeholder
    r"\.\.\.$",  # the rest of the message
    r"\d+\.\d+\.\d+",  # a version
    # The page's examples.
    r"(?<=provider )oidc(?= \()",
    r"user <user>",
    r"(?<=\(role )user",
    r"GET /api/v1/functions/list",
    r"(?<=HTTP )401",
    r"self-signed certificate(?=:)",  # what the TLS library says
    r"fatal: .*",  # what git says
    r"(?<=add it to )include",  # or `tool.include`
    r"origin/main",
    r"plugin_chat_is_temp",
    r"(?<=delete )3",
    r"(?<=of )4",
    r"a, b, c",
]
# Where one string of the source ends and the next starts. Both sides are checked.
JOINS = [
    r"(?<=--ca-cert\))(?=\))",
    r"(?<=source)(?=\.git )",
    r"(?<=plugin\.yaml: source)",
    r"(?=CHANGELOG\.md has)",
    r"(?<=: )(?=changed since )",  # after the id of a `FAIL` line
    r"(?<=: )(?=undefined names)",
    r"(?<=\(run `)(?=owpp version )",  # the command of a `FAIL` line
    r"(?=`\)$)",
    r"(?<=code changed)",
    r"(?=DEFAULT_INTERFACE_SETTINGS=)",
    r"(?<=true\}')",
]


def quotes() -> list[str]:
    """The messages the page quotes, without the word that starts the printed line."""
    found = []
    for i, part in enumerate(re.split(r"^```", PAGE, flags=re.M)):
        if i % 2:  # in a code block: its first line is the language
            language, _, body = part.partition("\n")
            found += body.splitlines() if not language else []
        else:
            spans = re.findall(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", part)
            for ticks, span in spans:
                span = span.strip() if len(ticks) > 1 else span
                if span.count(" ") >= 2 and not span.startswith(COMMANDS) and span not in NOT_OWPP:
                    found.append(span)
    return list(dict.fromkeys(re.sub(r"^(error: |FAIL +|warn +)", "", q) for q in found))


def source_strings() -> list[str]:
    """Each string in src/owpp, an f-string as the text between its values. Bare strings
    (docstrings) are left out."""
    found = []
    for path in sorted((ROOT / "src" / "owpp").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        bare = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
        found += [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in bare
        ]
    return found


def pieces(quote: str) -> list[str]:
    """The text of a quote that the source must hold: what is left between values and joins,
    where it has a word in it."""
    cut = re.split("|".join(VALUES + JOINS), quote)
    return [piece for piece in cut if re.search(r"[A-Za-z]{2}", piece)]


QUOTES = quotes()
SOURCE = source_strings()


def test_there_are_quotes_to_check():
    """One of each form: from a code block, and inline."""
    assert len(QUOTES) > 20
    assert "<url>/health did not answer in time" in QUOTES
    assert "OPEN_WEBUI_USERNAME and OPEN_WEBUI_PASSWORD go together: set both" in QUOTES


@pytest.mark.parametrize("quote", QUOTES)
def test_each_quoted_message_is_in_the_source(quote):
    """If owpp's message changed, change the quote on the page. If the quote shows a new example
    value, write it as a `<placeholder>`, or add it to VALUES."""
    for piece in pieces(quote):
        assert any(piece in string for string in SOURCE), (
            f"docs/troubleshooting.md quotes {quote!r}, but src/owpp has no string with {piece!r}"
        )


@pytest.mark.parametrize("pattern", VALUES + JOINS)
def test_each_value_and_join_is_used(pattern):
    """No entry outlives the quote that needed it."""
    assert any(re.search(pattern, quote) for quote in QUOTES), f"no quote has {pattern!r}"

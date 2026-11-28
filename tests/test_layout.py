"""The bundle's text layout (owpp.layout): reading what was written gives back what went in."""

from __future__ import annotations

import pytest

from owpp.layout import (
    add_blocks,
    data_line,
    fill,
    json_literal,
    read_data,
    take_blocks,
)

SOURCE = "__X_DATA__ = '{}'\n\n\ndef x():\n    return load(__X_DATA__)  # the data\n"
DATA = {"text": 'quotes " and \\ and é', "lines": "a\nb", "list": [1, None, True]}
# (how a block starts, its last line), in the order they are written
KINDS = [("def a():\n", "# --- end a ---"), ("def b():\n", "# --- end b ---")]
BLOCKS = [f"{first}    pass\n{end}\n" for first, end in KINDS]


def test_data_written_into_a_line_is_read_from_it():
    written = fill(SOURCE, "__X_DATA__", json_literal(DATA))
    assert "__X_DATA__" not in written
    match = data_line(SOURCE, "__X_DATA__").search(written)
    assert read_data(match) == DATA


def test_a_source_that_never_uses_its_placeholder_has_no_data_line():
    assert data_line("__X_DATA__ = '{}'\n", "__X_DATA__") is None


@pytest.mark.parametrize(
    "code",
    ['"""Header."""\nown = 1\n', '"""Header."""\nfrom __future__ import annotations\nown = 1\n'],
)
@pytest.mark.parametrize("chosen", [[0], [1], [0, 1]])
def test_blocks_put_after_the_header_are_taken_back_out(code, chosen):
    written = add_blocks(code, [BLOCKS[i] for i in chosen])
    assert written.startswith('"""Header."""\n')
    found, rest = take_blocks(written, KINDS)
    assert found == [(i, "\n" + BLOCKS[i]) for i in chosen]
    assert rest == code


def test_a_future_import_moves_above_the_blocks_and_stays_there():
    code = '"""Header."""\nimport os\nfrom __future__ import annotations\nown = 1\n'
    written = add_blocks(code, BLOCKS)
    assert written.startswith('"""Header."""\nfrom __future__ import annotations\n\ndef a():')
    _, rest = take_blocks(written, KINDS)
    assert rest == '"""Header."""\nfrom __future__ import annotations\nimport os\nown = 1\n'


def test_nothing_to_add_changes_nothing():
    code = '"""Header."""\nimport os\nfrom __future__ import annotations\n'
    assert add_blocks(code, []) == code


def test_code_without_a_header_has_no_blocks():
    code = "\ndef a():\n    pass\n# --- end a ---\n"
    assert take_blocks(code, KINDS) == ([], code)

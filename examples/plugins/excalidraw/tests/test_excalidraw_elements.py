"""The editor's element repair (static/elements.js), run with Node, and how the page gets it.
Run with `owpp test excalidraw`."""

import json
import shutil
import subprocess

import pytest

node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")


@pytest.fixture
def js(plugin_dir):
    """Call an export of static/elements.js with JSON arguments; returns its JSON result."""
    module = (plugin_dir / "static" / "elements.js").as_uri()

    def call(name: str, *args):
        script = (
            f"const m = await import({json.dumps(module)});"
            f"const convert = (els) => els.map((e) => ({{...e, converted: true}}));"
            f"const args = {json.dumps(list(args))};"
            f"const out = {json.dumps(name)} === 'normalize' ? m.normalize(args[0], convert)"
            f" : m[{json.dumps(name)}](...args);"
            "process.stdout.write(JSON.stringify(out));"
        )
        done = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(done.stdout)

    return call


@node
def test_a_bad_position_becomes_zero_and_a_bad_size_is_left_for_conversion(js):
    """Before conversion, a position that is not a finite number becomes 0, a number written as
    text becomes a number, and a size that is not a number is removed so that Excalidraw fills it
    in. What is not an element object is dropped, and each element gets an id.

    By hand: ask the model for a box at x "abc". The editor shows it at the left edge, not a
    blank canvas.
    """
    out = js(
        "repair",
        [
            {"type": "rectangle", "id": "a", "x": "abc", "y": "12", "width": True, "height": 5},
            "not an element",
            [1, 2],
            {"type": "ellipse", "x": 1, "y": 1},
        ],
        False,
    )
    assert out[0] == {"type": "rectangle", "id": "a", "x": 0, "y": 12, "height": 5}
    assert len(out) == 2 and out[1]["id"]


@node
def test_after_conversion_every_size_is_filled_in(js):
    """After conversion, a missing or broken width, height or angle becomes 0, a broken font size
    becomes 16, and an arrow with no usable points gets a short one.

    By hand: not visible: a broken size would blank the canvas.
    """
    out = js(
        "repair",
        [
            {"type": "text", "id": "t", "x": 0, "y": 0, "fontSize": "big"},
            {"type": "arrow", "id": "r", "x": 0, "y": 0, "points": [[0, "x"], "no"]},
        ],
        True,
    )
    assert out[0] == {
        "type": "text",
        "id": "t",
        "x": 0,
        "y": 0,
        "fontSize": 16,
        "width": 0,
        "height": 0,
        "angle": 0,
    }
    assert out[1]["points"] == [[0, 0], [1, 0]]


@node
def test_a_bound_arrow_without_a_position_runs_between_its_shapes(js):
    """An arrow with start and end ids but no x/y is routed from the edge of its first shape to
    the edge of its second, instead of from the canvas origin.

    By hand: ask the model for two boxes side by side and an arrow between them, without
    coordinates for the arrow. It runs from the right side of the first box to the left side of
    the second.
    """
    a = {"type": "rectangle", "id": "a", "x": 0, "y": 0, "width": 100, "height": 100}
    b = {"type": "rectangle", "id": "b", "x": 300, "y": 0, "width": 100, "height": 100}
    arrow = {"type": "arrow", "id": "r", "start": {"id": "a"}, "end": {"id": "b"}}
    out = js("repair", [a, b, arrow], False)
    assert out[2]["x"] == 100 and out[2]["y"] == 50
    assert out[2]["points"] == [[0, 0], [200, 0]]


@node
def test_normalize_repairs_converts_and_repairs_again(js):
    """normalize repairs the elements, hands them to Excalidraw's conversion, and repairs what
    comes back.

    By hand: every drawing the model makes goes through it; see the tests above.
    """
    out = js("normalize", [{"type": "rectangle", "id": "a", "x": "1", "y": 2}])
    assert out == [
        {
            "type": "rectangle",
            "id": "a",
            "x": 1,
            "y": 2,
            "converted": True,
            "width": 0,
            "height": 0,
            "angle": 0,
        }
    ]


def test_the_page_loads_the_repair_from_open_webui(owui, plugin):
    """The editor page imports elements.js from the plugin's own prefix, in both modes, and
    Open-WebUI serves it to a signed-in user as JavaScript.

    By hand: open the editor and look at the network panel: /excalidraw/elements.js loads from
    Open-WebUI, with or without EXCALIDRAW_ASSETS_URL.
    """
    page = plugin.module._editor_page("s.1.abc")
    assert "await import(`${base}/elements.js`)" in page
    user = owui.add_user("Ada")
    got = owui.client(user).get("/excalidraw/elements.js")
    assert got.status_code == 200
    assert "javascript" in got.headers["content-type"]
    assert "export const normalize" in got.text

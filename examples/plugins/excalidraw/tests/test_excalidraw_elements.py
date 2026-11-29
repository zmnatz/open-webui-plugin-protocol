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


@pytest.fixture
def with_conversion(plugin_dir):
    """Call normalize with a converter written out by the test, standing in for Excalidraw's
    conversion doing something to the elements it is handed."""
    module = (plugin_dir / "static" / "elements.js").as_uri()

    def call(convert: str, elements):
        script = (
            f"const m = await import({json.dumps(module)});"
            f"const convert = {convert};"
            f"process.stdout.write(JSON.stringify(m.normalize({json.dumps(elements)}, convert)));"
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


def bound_box(**over):
    """A stored rectangle with text bound to it, as the editor saves one."""
    return {
        "type": "rectangle",
        "id": "a",
        "x": 0,
        "y": 0,
        "width": 250,
        "height": 70,
        "seed": 1,
        "boundElements": [{"type": "text", "id": "t"}],
        **over,
    }


def bound_text(**over):
    """The text element bound to `bound_box`, small enough to fit it unless told otherwise."""
    return {
        "type": "text",
        "id": "t",
        "x": 10,
        "y": 20,
        "width": 230,
        "height": 25,
        "seed": 2,
        "text": "API",
        "containerId": "a",
        **over,
    }


@node
def test_text_that_no_longer_fits_is_handed_back_as_the_shape_label(js):
    """A box whose bound text is wider than the box is given that text as its `label`, with the
    old text element removed, so the conversion makes fitted text again. The width is kept, so the
    box does not push into its neighbours, and the style of the text goes with the label.

    By hand: ask for a diagram, then ask to rename a box with a much longer name. The words wrap
    inside the box instead of hanging out of it on both sides.
    """
    box = bound_box(boundElements=[{"type": "text", "id": "t"}, {"type": "arrow", "id": "r"}])
    text = bound_text(
        x=-80,
        width=410,
        text="onChange -> hash check, 700 ms debounce",
        fontSize=20,
        textAlign="center",
        strokeColor="#1e1e1e",
    )
    out = js("fit", [box, text, {"type": "arrow", "id": "r", "x": 0, "y": 0, "seed": 3}])
    assert [e["id"] for e in out] == ["a", "r"]
    assert out[0]["label"] == {
        "fontSize": 20,
        "textAlign": "center",
        "strokeColor": "#1e1e1e",
        "text": "onChange -> hash check, 700 ms debounce",
    }
    assert out[0]["boundElements"] == [{"type": "arrow", "id": "r"}]
    assert out[0]["width"] == 250 and out[0]["height"] == 70


@node
def test_a_label_written_as_plain_text_is_kept(js):
    """read_excalidraw reports a label as plain text, but the conversion only accepts {text: ...}
    and drops the rest; `fit` writes it in the form the conversion expects. A box that has no
    usable size of its own is left to the conversion, which sizes it from its text.

    By hand: read the drawing, then show it again unchanged; every box keeps its words.
    """
    box = {
        "type": "rectangle",
        "id": "a",
        "x": 0,
        "y": 0,
        "width": 250,
        "height": 70,
        "label": "API",
    }
    circle = {"type": "ellipse", "id": "b", "x": 0, "y": 0, "width": 0, "height": 0, "label": "DB"}
    arrow = {
        "type": "arrow",
        "id": "r",
        "x": 0,
        "y": 0,
        "width": 120,
        "height": 0,
        "label": "calls",
    }
    out = js("fit", [box, circle, arrow])
    assert out[0]["label"] == {"text": "API"}
    assert "width" not in out[1] and "height" not in out[1]
    assert out[2]["label"] == {"text": "calls"}
    assert out[2]["width"] == 120 and out[2]["height"] == 0


@node
def test_fit_leaves_alone_what_already_fits(js):
    """A drawing whose text fits its boxes, and whose labels are already objects, is returned
    untouched: the same elements, so nothing is rebuilt and no id changes.

    By hand: open a drawing the editor saved earlier; it is exactly as it was left.
    """
    fitting = bound_text(width=230, height=25)
    assert js("fit", [bound_box(), fitting]) == [bound_box(), fitting]


@node
def test_the_words_of_a_stored_box_stay_where_they_were(with_conversion):
    """The conversion reads a text element's x/y as the middle of the words, where the editor
    saved the corner, so it shifts them half their own size up and to the left and they walk out
    of the box a little further on every pass. normalize puts a stored text's place and size back;
    the position of a skeleton's own text is left to the conversion, which is what measures it.

    By hand: open a drawing the editor saved, reload the page a few times; the words stay in the
    middle of their box instead of drifting out of it towards the upper left.
    """
    centring = (
        "(els) => els.map((e) => (e.type !== 'text' ? e"
        " : { ...e, x: e.x - e.width / 2, y: e.y - e.height / 2 }))"
    )
    box, text = with_conversion(centring, [bound_box(), bound_text()])
    assert (text["x"], text["y"], text["width"], text["height"]) == (10, 20, 230, 25)
    assert box["id"] == "a"

    # a text of its own, which the model placed, keeps the position the conversion measured
    lonely = with_conversion(
        centring,
        [{"type": "text", "id": "t", "x": 10, "y": 20, "width": 230, "height": 25, "text": "API"}],
    )
    assert (lonely[0]["x"], lonely[0]["y"]) == (10 - 230 / 2, 20 - 25 / 2)


@node
def test_normalize_refits_a_box_whose_text_was_edited(js):
    """normalize hands the elements to the conversion twice when a box needs refitting, since only
    a pass through it can make fitted text, and the first pass is what turns a skeleton into the
    full elements to check. A drawing that needs nothing is converted once.

    By hand: rename a box, wait for the save, reload the page; the words are inside the box.
    """
    edited = [bound_box(), bound_text(width=410, height=25, text="A much longer label")]
    out = js("normalize", edited)
    assert [e["id"] for e in out] == ["a"]
    assert out[0]["label"]["text"] == "A much longer label" and out[0]["converted"]

    plain = js("normalize", [{"type": "rectangle", "id": "a", "x": 0, "y": 0, "seed": 1}])
    assert plain[0]["converted"] and "label" not in plain[0]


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

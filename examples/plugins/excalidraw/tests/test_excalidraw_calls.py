"""The model's drawing calls, on the test harness, with Open-WebUI's tool sandbox off and on. With
it off, the installed tool is the real tool.py. With it on, the tool is a stub that only answers
that each call is recorded, and the function makes the call, so these tests talk to the model
through owpp's `Talk` (conftest.py).

Run with `owpp test excalidraw`."""

import json

import pytest

from owpp.stubtool import recorded_answer

RECT = {"type": "rectangle", "id": "a", "x": 0, "y": 0, "width": 160, "height": 80}
# What the installed tool (the stub of tool.py) answers for every call.
RECORDED = recorded_answer("excalidraw")


def scene(owui, chat_id):
    return owui.chat(chat_id).meta["excalidraw"]


# ---- each method -----------------------------------------------------------------------


def test_show_creates_the_drawing_and_asks_the_filter_for_the_editor(owui, talk):
    """show_excalidraw stores the elements in the chat (version 1, written by the tool). The model
    reads a result that asks the filter to add the editor, and holds no HTML to copy.

    By hand: in a new chat with the tool on, ask "draw a rectangle". The editor opens at this
    chat's /excalidraw/view/ URL with one rectangle in it.
    """
    result = json.loads(talk.call("show_excalidraw", elements=[RECT]))
    assert result["version"] == 1
    assert result["excalidraw_artifact"] is True
    assert "iframe" not in json.dumps(result)
    assert scene(owui, talk.chat_id)["elements"] == [RECT]
    assert scene(owui, talk.chat_id)["writer"] == "tool"


def test_show_again_without_elements_changes_nothing(talk):
    """Calling show_excalidraw again with no elements only shows the drawing; the version stays the
    same.

    By hand: after the first drawing, ask "show the drawing again". It is the same drawing.
    """
    talk.call("show_excalidraw", elements=[RECT])
    assert json.loads(talk.call("show_excalidraw"))["version"] == 1


def test_the_drawing_is_kept_beside_the_chats_other_metadata(owui, plugin, ada, talk_in):
    """The drawing is stored alongside the chat's other metadata, such as its tags, and they are
    kept.

    By hand: tag a chat, then have the model draw in it. The tag is still there.
    """
    chat = owui.add_chat(ada, meta={"tags": ["work"]})
    talk_in(chat, user=ada).call("show_excalidraw", elements=[RECT])
    assert owui.chat(chat).meta["tags"] == ["work"]


def test_upsert_merges_by_id_and_gives_new_elements_an_id(owui, talk):
    """upsert_excalidraw_elements updates the elements whose id matches and adds the rest, giving
    each new one an id.

    By hand: after a rectangle, ask the model to "move the rectangle right and add the text hi".
    The rectangle moves (there is not a second one) and the text appears.
    """
    talk.call("show_excalidraw", elements=[RECT])
    result = talk.call(
        "upsert_excalidraw_elements",
        elements=[{**RECT, "x": 50}, {"type": "text", "x": 0, "y": 0, "text": "hi"}],
    )
    assert result == "Updated. The open editor will show it shortly (version 2)."
    elements = scene(owui, talk.chat_id)["elements"]
    assert elements[0] == {**RECT, "x": 50}
    assert elements[1]["text"] == "hi" and elements[1]["id"]


def test_models_may_pass_elements_as_json_text(owui, talk):
    """Elements passed as a JSON string, as some models do, are accepted.

    By hand: not reliably repeatable: whether the model sends a string depends on the model.
    """
    talk.call("upsert_excalidraw_elements", elements=json.dumps(RECT))
    assert scene(owui, talk.chat_id)["elements"] == [RECT]


def test_replace_discards_everything_and_delete_takes_bound_text_with_its_shape(owui, talk):
    """replace_excalidraw_elements discards the drawing and stores exactly what it is given.
    Deleting a shape also deletes the text bound to it.

    By hand: ask for a box labelled B and a second box, then "delete box B". Its label goes with
    it, and the other box stays.
    """
    label = {"type": "text", "id": "t", "containerId": "b", "x": 0, "y": 0, "text": "B"}
    replaced = talk.call("replace_excalidraw_elements", elements=[{**RECT, "id": "b"}, label, RECT])
    assert replaced == "Replaced (version 1)."
    assert [e["id"] for e in scene(owui, talk.chat_id)["elements"]] == ["b", "t", "a"]
    assert talk.call("delete_excalidraw_elements", ids=["b"]) == "Deleted (version 2)."
    assert [e["id"] for e in scene(owui, talk.chat_id)["elements"]] == ["a"]


def test_read_shows_the_model_a_compact_drawing(talk):
    """read_excalidraw gives the model a compact drawing: rendering detail (roughness, seed) and
    deleted elements are left out, a shape's bound text becomes its label, and an arrow's
    binding is shown as start: {id}.

    By hand: draw a labelled box with an arrow from it, then ask the model to describe the
    drawing. It names the box by its label and says the arrow starts at it.
    """
    talk.call(
        "replace_excalidraw_elements",
        elements=[
            {**RECT, "roughness": 1, "seed": 99},
            {"type": "text", "id": "t", "containerId": "a", "x": 0, "y": 0, "text": "API"},
            {"type": "ellipse", "id": "gone", "x": 0, "y": 0, "isDeleted": True},
            {
                "type": "arrow",
                "id": "r",
                "x": 0,
                "y": 0,
                "points": [[0, 0], [1, 0]],
                "startBinding": {"elementId": "a"},
            },
        ],
    )
    read = json.loads(talk.call("read_excalidraw"))
    assert read["version"] == 1
    assert read["elements"] == [
        {**RECT, "label": "API"},
        {
            "id": "r",
            "type": "arrow",
            "x": 0,
            "y": 0,
            "points": [[0, 0], [1, 0]],
            "start": {"id": "a"},
        },
    ]


@pytest.mark.parametrize(
    "chat_id",
    ["temporary:sid123:0b9f3f2e-1c5d-4f5e-9a39-2a8f1c7d3e10", "local:abc"],
    ids=["temporary", "legacy local"],
)
def test_a_temporary_chat_keeps_its_drawing_in_memory(owui, plugin, talk_in, chat_id):
    """In a temporary chat (id temporary:..., or local:... in older Open-WebUI), the drawing is
    kept in memory, not in the database.

    By hand: start a temporary chat, ask for a drawing, then ask the model to describe it. It
    reads back what it drew.
    """
    talk = talk_in(chat_id)
    talk.call("show_excalidraw", elements=[RECT])
    assert json.loads(talk.call("read_excalidraw"))["elements"] == [RECT]


def test_without_a_saved_chat_the_model_is_told_what_to_do(owui, plugin, talk_in):
    """With no chat id, or a chat not saved yet, the model reads what to do ("send a message
    first", "not saved yet"), and the rest of the request goes on.

    By hand: hard to catch: it only happens before a new chat's first message is saved.
    """
    assert "send a message first" in talk_in(None).call("show_excalidraw")
    assert "not saved yet" in talk_in("no-such-chat").call("show_excalidraw")


def test_arguments_the_drawing_cannot_take_are_an_error_for_that_call_only(owui, talk):
    """Elements that are not JSON give the model an error for that call. The other calls of the
    round are still made.

    By hand: not reliably repeatable: it depends on the model sending broken JSON.
    """
    broken, made = talk.ask(
        ("upsert_excalidraw_elements", {"elements": "{not json"}),
        ("upsert_excalidraw_elements", {"elements": [RECT]}),
    )
    assert broken.startswith("Error:")
    assert made == "Updated. The open editor will show it shortly (version 1)."
    assert scene(owui, talk.chat_id)["elements"] == [RECT]


# ---- when the function makes a call ---------------------------------------------------


@pytest.mark.parametrize("sandbox", [True], indirect=True, ids=["sandbox on"])
def test_the_stub_only_answers_and_the_function_makes_the_call(owui, talk):
    """With the tool sandbox on, the installed tool is a stub: its answer changes nothing. The
    function makes the call just before the model's next call, and the model reads the real
    result. (How owpp makes the calls, and keeps each from being made twice, is tested in owpp.)

    By hand: with ENABLE_TOOL_SANDBOX=true, ask for a drawing. The editor shows it, and the
    model's reply describes what it drew, not the stub's answer.
    """
    tool = owui.tool("excalidraw")
    assert tool.call("show_excalidraw", elements=[RECT], chat_id=talk.chat_id) == RECORDED
    assert "excalidraw" not in owui.chat(talk.chat_id).meta
    assert json.loads(talk.call("show_excalidraw", elements=[RECT]))["version"] == 1


def test_an_agent_is_told_to_put_the_editor_in_its_reply(owui, plugin, ada):
    """Open-WebUI runs no filter for an agent's reply, so the result of show_excalidraw carries
    the editor's block, and the agent adds it.

    By hand: ask a coding agent for a drawing. The editor opens in the side panel.
    """
    chat_id = owui.add_chat(ada)
    show = owui.tool("excalidraw").instance.show_excalidraw
    result = json.loads(owui.run(show(__chat_id__=chat_id, __model__={"agent": {}})))
    assert "Do not paste" in result["status"]
    agent = {"agent": {"provider": "claude-code"}}
    result = json.loads(owui.run(show(__chat_id__=chat_id, __model__=agent)))
    assert f'<iframe src="/excalidraw/view/{chat_id}"' in result["status"]


@pytest.mark.parametrize("sandbox", [False], indirect=True, ids=["sandbox off"])
def test_the_real_tool_makes_the_call_and_answers_for_itself(owui, talk):
    """With the tool sandbox off, the installed tool is the real one: the call changes the drawing
    at once and its answer is the real result, a read included. It needs no help from the function,
    so a call from a `run_program` program works too.

    By hand: with ENABLE_TOOL_SANDBOX=false, ask for a drawing and then "what is in it?". The
    model describes the drawing, and the tool call shows the drawing's elements, not "recorded".
    """
    tool = owui.tool("excalidraw")
    result = json.loads(tool.call("show_excalidraw", elements=[RECT], chat_id=talk.chat_id))
    assert result["version"] == 1
    assert scene(owui, talk.chat_id)["elements"] == [RECT]
    read = json.loads(tool.call("read_excalidraw", chat_id=talk.chat_id))
    assert read["version"] == 1 and read["elements"][0]["id"] == "a"

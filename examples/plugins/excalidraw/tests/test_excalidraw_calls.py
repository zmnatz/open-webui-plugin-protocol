"""The model's drawing calls, which the function makes in its `request` hook, on the test harness.
The tool only answers that each call is waiting (it may run in Open-WebUI's tool sandbox, which
cannot reach the chat), so these tests talk to the model through `Talk` (conftest.py).

Run with `owpp test excalidraw`."""

import copy
import hashlib
import json

import pytest

RECT = {"type": "rectangle", "id": "a", "x": 0, "y": 0, "width": 160, "height": 80}
# What the tool answers for every call: the function makes the call (tool.py).
PENDING = {"excalidraw_call": "pending"}
DENIED = "Tool call denied by the user."


NOT_APPLIED = "Not applied: the reply stopped before this change was saved."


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


def test_the_tool_only_answers_and_the_function_makes_the_call(owui, talk):
    """The tool's answer changes nothing: the call is made just before the model's next call,
    and the model reads the real result.

    By hand: with ENABLE_TOOL_SANDBOX=true, ask for a drawing. The editor shows it, and the
    model's reply describes what it drew, not a pending call.
    """
    tool = owui.tool("excalidraw")
    assert tool.call("show_excalidraw", elements=[RECT], chat_id=talk.chat_id) == PENDING
    assert "excalidraw" not in owui.chat(talk.chat_id).meta
    assert json.loads(talk.call("show_excalidraw", elements=[RECT]))["version"] == 1


def test_a_call_is_made_once_though_every_round_sees_it(owui, talk):
    """Open-WebUI sends the model every tool result of the reply again in each round. The function
    makes each call once, and the model reads the same result each time.

    By hand: ask for a box, then in the same message for a second one ("draw A, then add B").
    The drawing has one A and one B, at version 2.
    """
    first = talk.call("upsert_excalidraw_elements", elements=[RECT])
    talk.call("upsert_excalidraw_elements", elements=[{**RECT, "id": "b"}])
    assert talk.read[0] == first  # round 3 still shows round 2's result
    assert scene(owui, talk.chat_id)["version"] == 2


def test_calls_of_one_round_are_made_in_the_order_asked(owui, talk):
    """When the model asks for several calls at once, they are made in that order.

    By hand: ask the model to "add a box and then delete it" in one go. The drawing ends empty.
    """
    added, deleted = talk.ask(
        ("upsert_excalidraw_elements", {"elements": [RECT]}),
        ("delete_excalidraw_elements", {"ids": ["a"]}),
    )
    assert added == "Updated. The open editor will show it shortly (version 1)."
    assert deleted == "Deleted (version 2)."
    assert scene(owui, talk.chat_id)["elements"] == []


def test_a_call_the_user_denied_is_not_made(owui, talk):
    """With tool approval on, a call the user denies never runs: there is no answer from the tool,
    so the function makes nothing.

    By hand: turn on tool approval, ask for a drawing and deny the call. No drawing is made.
    """
    (result,) = talk.ask(("show_excalidraw", {"elements": [RECT]}), denied=(0,))
    assert result == DENIED
    assert "excalidraw" not in owui.chat(talk.chat_id).meta


def test_a_change_the_reply_stopped_before_is_never_made_later(owui, talk):
    """When the user presses Stop after the tool answered but before the model's next call, the
    change was never made. It is not made later either (the user may have changed the drawing
    since): from the next message on, the model reads that it was not applied.

    By hand: ask for a drawing and press Stop as soon as the tool call shows. There is no
    drawing. Ask "did that work?": the model says the change was not applied.
    """
    talk.ask(("show_excalidraw", {"elements": [RECT]}), stop=True)
    (result,) = talk.say()
    assert result.startswith(NOT_APPLIED)
    assert "excalidraw" not in owui.chat(talk.chat_id).meta


def test_a_change_made_before_the_reply_stopped_is_not_made_twice(owui, talk):
    """When the user presses Stop after the change was made, the saved reply still holds the
    tool's answer. On the next message the model reads the real result, and the change is not
    made again. This holds after later rounds too, in which Open-WebUI sends the tool's answer
    again.

    By hand: ask for two drawing changes in one message, wait for the editor to show both, then
    press Stop while the model writes. Ask "did that work?": the model says yes to both, and the
    drawing is at version 2.
    """
    first = talk.call("upsert_excalidraw_elements", elements=[RECT])
    second = talk.call("upsert_excalidraw_elements", elements=[{**RECT, "id": "b"}])
    assert talk.say() == [first, second]
    assert scene(owui, talk.chat_id)["version"] == 2


def test_another_tools_result_that_looks_like_the_answer_is_left_alone(owui, plugin, talk):
    """Only a call to one of this tool's methods is made: another tool whose result happens to be
    the same text is left as it is.

    By hand: not visible: it needs a second tool that returns exactly this text.
    """
    text = json.dumps(PENDING, separators=(",", ":"))
    talk.other_tool("fetch", text)
    assert talk.next_round() == [text]
    assert "excalidraw" not in owui.chat(talk.chat_id).meta


def test_a_method_open_webui_renamed_is_made_and_saved(owui, talk):
    """When an earlier tool of the chat has a method of the same name, Open-WebUI gives the model
    this tool's method with the tool id in front, once per clash. It shortens a name over 64
    characters with a hash. The call is made under either name, and the outlet saves its result.
    Another tool's method whose name only ends the same is left alone.

    By hand: add a second tool with a method named show_excalidraw. Turn on both tools, then ask
    for a drawing. The editor shows it.
    """
    long = "excalidraw_" * 4 + "replace_excalidraw_elements"
    talk.names = {
        "show_excalidraw": "excalidraw_show_excalidraw",
        "replace_excalidraw_elements": f"{long[:55]}_{hashlib.sha256(long.encode()).hexdigest()[:8]}",
        "upsert_excalidraw_elements": "my_upsert_excalidraw_elements",
    }
    show, replace, other = talk.ask(
        ("show_excalidraw", {"elements": [RECT]}),
        ("replace_excalidraw_elements", {"elements": [RECT, {**RECT, "id": "b"}]}),
        ("upsert_excalidraw_elements", {"elements": [{**RECT, "id": "c"}]}),
    )
    assert json.loads(show)["version"] == 1
    assert replace == "Replaced (version 2)."
    assert json.loads(other) == PENDING
    talk.say()
    talk.names = {"delete_excalidraw_elements": "excalidraw_delete_excalidraw_elements"}
    talk.ask(("delete_excalidraw_elements", {"ids": ["b"]}), stop=True)
    (deleted,) = [i for i in talk.finish()["messages"][-1]["output"] if i.get("output")]
    assert deleted["output"][0]["text"] == "Deleted (version 3)."
    assert [e["id"] for e in scene(owui, talk.chat_id)["elements"]] == ["a"]


def test_the_images_of_a_tool_result_do_not_end_the_reply(owui, talk):
    """Open-WebUI sends the images of tool results to the model in a message of their own, as the
    user. That message is not the user's: a change asked for before it is still made.

    By hand: with a tool on that returns an image, ask for the image and a drawing in one
    message. The drawing is made.
    """
    talk.ask(("upsert_excalidraw_elements", {"elements": [RECT]}), stop=True)
    talk.other_tool("camera", "A photo.", image="data:image/png;base64,AAAA")
    assert talk.next_round() == [
        "Updated. The open editor will show it shortly (version 1).",
        "A photo.",
    ]
    assert scene(owui, talk.chat_id)["elements"] == [RECT]


def test_a_request_with_no_drawing_call_does_not_read_the_chat(owui, plugin, talk, monkeypatch):
    """The filter is global, so its request hook runs before every call to the model. Without a
    drawing call waiting, it neither reads nor writes the chat, even when the chat has a drawing.

    By hand: not visible: chats without the tool answer as before.
    """
    talk.call("show_excalidraw", elements=[RECT])
    talk.finish()
    touched = []

    async def spy(*args, **kwargs):
        touched.append(args)

    monkeypatch.setattr(plugin.module, "plugin_chat_read", spy)
    monkeypatch.setattr(plugin.module, "plugin_chat_update", spy)
    body = {"messages": [*talk.messages, {"role": "user", "content": "hi"}]}
    assert plugin.call("request", copy.deepcopy(body), chat_id=talk.chat_id) == body
    assert touched == []


# ---- the record of the calls made -----------------------------------------------------


def test_a_reply_the_browser_kept_with_the_tools_answers_reads_the_real_results(owui, talk):
    """The outlet saves the real results in the reply, but the browser keeps its copy with the
    tool's answers, and sends it again. The chat still records each call, so the model reads
    the real result, and the change is not made twice. Ending a reply writes nothing to the chat.

    By hand: in a temporary chat, ask for a drawing. When the reply ends, ask "did that work?":
    the model says yes, and the drawing is at version 1.
    """
    first = talk.call("upsert_excalidraw_elements", elements=[RECT])
    before = owui.chat(talk.chat_id).meta
    talk.finish(kept=True)
    assert owui.chat(talk.chat_id).meta == before
    assert talk.say() == [first]
    assert scene(owui, talk.chat_id)["version"] == 1


def test_a_read_of_an_earlier_reply_keeps_only_its_version(owui, talk):
    """A read's result is the whole drawing. Once its reply is over, the next change keeps only
    the version in the record, so many reads of a big drawing do not fill the chat. The reply
    that makes the change still shows the model the whole drawing; the next message does not.

    By hand: not visible: it is the chat's metadata, under excalidraw.calls.
    """
    talk.call("show_excalidraw", elements=[RECT])
    full = talk.call("read_excalidraw")
    assert json.loads(full)["elements"]
    talk.say()
    talk.call("upsert_excalidraw_elements", elements=[{**RECT, "id": "b"}])
    assert talk.read[1] == full  # this reply keeps what the model read
    done = "Read version 1 of the drawing. Call read_excalidraw again to see it now."
    assert scene(owui, talk.chat_id)["calls"][talk.call_ids[1]] == done
    assert talk.say()[1] == done


def test_the_record_keeps_the_last_100_calls(owui, talk):
    """A chat whose replies keep stopping does not grow its record for ever: past 100 calls, the
    oldest goes. A call of the reply being written always stays, so it is never made twice.

    By hand: not visible: it is the chat's metadata, under excalidraw.calls.
    """
    for i in range(101):
        talk.call("upsert_excalidraw_elements", elements=[{**RECT, "id": f"e{i}"}])
        talk.say()  # each reply stopped after its change: its record stays
    calls = scene(owui, talk.chat_id)["calls"]
    assert len(calls) == 100
    assert talk.call_ids[0] not in calls and talk.call_ids[100] in calls
    assert scene(owui, talk.chat_id)["version"] == 101

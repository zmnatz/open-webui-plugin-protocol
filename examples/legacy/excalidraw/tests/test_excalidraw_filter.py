"""The Excalidraw filter: the artifact it adds to replies, and the editor page and API it
serves, on the test harness. Run with `owpp test excalidraw`."""

import json
import re

import pytest

RECT = {"type": "rectangle", "id": "a", "x": 0, "y": 0, "width": 160, "height": 80}


@pytest.fixture
def chat(owui, plugin, ada, talk_in):
    """A chat with a drawing in it, made by the model."""
    chat_id = owui.add_chat(ada)
    talk_in(chat_id, user=ada).call("show_excalidraw", elements=[RECT])
    return chat_id


@pytest.fixture
def model(owui, plugin, ada, chat, talk_in):
    """The model, answering Ada in that chat."""
    return talk_in(chat, user=ada)


def token_for(owui, ada, chat):
    page = owui.client(ada).get(f"/excalidraw/view/{chat}")
    assert page.status_code == 200
    return re.search(r'const token = "([^"]+)";', page.text).group(1)


# ---- outlet: the artifact ------------------------------------------------------------


EDITOR = (
    '<iframe src="/excalidraw/view/c1" title="Excalidraw" '
    'style="position:fixed;inset:0;width:100%;height:100%;border:0" '
    'allow="clipboard-read; clipboard-write"></iframe>'
)


def reply_with_tool_result(earlier: list | None = None, chat_id: str | None = "c1") -> dict:
    result = json.dumps({"version": 1, "excalidraw_artifact": True})
    return {
        "id": "m2",
        "chat_id": chat_id,
        "messages": [
            *(earlier or []),
            {"role": "user", "content": "draw it"},
            {
                "id": "m2",
                "role": "assistant",
                "content": "Here it is.",
                "output": [{"type": "function_call_output", "output": result + "\n(context)"}],
            },
        ],
    }


def test_the_tools_artifact_is_added_to_the_reply_as_an_html_block(plugin):
    """When show_excalidraw ran in the reply, the filter appends the chat's editor to it as an
    html code block.

    By hand: ask the model to draw something. The reply ends with an html code block and the
    editor opens in the Artifacts panel.
    """
    body = plugin.outlet(reply_with_tool_result())
    reply = body["messages"][-1]
    assert reply["content"] == f"Here it is.\n\n```html\n{EDITOR}\n```"
    assert reply["output"][-1]["type"] == "message"


def test_a_result_wrapped_by_a_coding_agents_mcp_call_adds_the_editor_too(plugin):
    """A coding agent calls the tool through Open-WebUI's MCP server, which gives the result as
    `[{"type": "text", "text": "<the result>"}]`. The filter finds the result inside it.

    By hand: in a chat with a coding agent that has the tool, ask it to draw. The editor opens in
    the Artifacts panel, and the reply ends with an html code block.
    """
    result = json.dumps({"version": 1, "excalidraw_artifact": True})
    wrapped = json.dumps([{"type": "text", "text": result}])
    body = reply_with_tool_result()
    body["messages"][-1]["output"] = [
        {"type": "function_call_output", "output": [{"type": "input_text", "text": wrapped}]}
    ]
    assert EDITOR in plugin.outlet(body)["messages"][-1]["content"]


def test_the_chat_id_may_come_from_the_metadata(plugin):
    """With no chat id in the outlet's body, the filter takes it from __metadata__. With neither,
    it leaves the reply alone.

    By hand: not visible: Open-WebUI sends both.
    """
    body = plugin.outlet(reply_with_tool_result(chat_id=None), chat_id="c1")
    assert EDITOR in body["messages"][-1]["content"]
    body = plugin.outlet(reply_with_tool_result(chat_id=None))
    assert body["messages"][-1]["content"] == "Here it is."


def test_an_artifact_an_earlier_reply_already_shows_is_not_added_again(plugin):
    """When an earlier reply in the chat already shows the editor, it is not appended again.

    By hand: in a chat that has a drawing, ask the model to show the drawing again. The new
    reply has no second html block, and the Artifacts panel still shows one editor.
    """
    earlier = [{"role": "assistant", "content": f"```html\n{EDITOR}\n```"}]
    body = plugin.outlet(reply_with_tool_result(earlier))
    assert body["messages"][-1]["content"] == "Here it is."


def test_a_reply_without_the_tool_passes_through(plugin):
    """A reply in which the tool was not called is left exactly as it was.

    By hand: ask something that needs no drawing ("say hi"). The reply has no html block.
    """
    body = {"messages": [{"role": "assistant", "content": "hi"}]}
    assert plugin.outlet(json.loads(json.dumps(body))) == body


def saved_results(body: dict) -> list[str]:
    """The tool results of the reply, as the outlet leaves them to be saved."""
    return [
        "".join(part["text"] for part in item["output"])
        for item in body["messages"][-1]["output"]
        if item["type"] == "function_call_output"
    ]


def test_the_reply_is_saved_with_the_real_results_and_the_editor(owui, plugin, ada, talk_in):
    """The tool's answers in the finished reply become the results the model read, so the chat
    shows them and later messages send them. show_excalidraw's result adds the editor.

    By hand: ask for a drawing, then open the tool call under the reply: its result has the
    drawing's version, not the stub's answer. The editor opens in the Artifacts panel.
    """
    talk = talk_in(owui.add_chat(ada), user=ada)
    shown = talk.call("show_excalidraw", elements=[RECT])
    body = talk.finish()
    assert saved_results(body) == [shown]
    assert "owpp_call" not in json.dumps(body)
    assert f"/excalidraw/view/{talk.chat_id}" in body["messages"][-1]["content"]


def test_a_call_still_waiting_when_the_reply_ends_is_made(owui, plugin, ada, talk_in):
    """If the reply ends before the model's next call (so the request hook did not run), the
    outlet makes the call and saves its result.

    By hand: not reliably repeatable: Open-WebUI calls the model again after every tool call.
    """
    talk = talk_in(owui.add_chat(ada), user=ada)
    talk.ask(("show_excalidraw", {"elements": [RECT]}), stop=True)
    (result,) = saved_results(talk.finish())
    assert json.loads(result)["version"] == 1
    assert owui.chat(talk.chat_id).meta["excalidraw"]["elements"] == [RECT]


# ---- the editor page -----------------------------------------------------------------


def test_the_page_needs_a_signed_in_user(owui, chat):
    """The editor page needs a signed-in user. A browser is sent to the sign-in page, with a
    redirect back; any other client gets 401.

    By hand: copy the editor's URL, /excalidraw/view/<chat id>, into a private window. You land
    on /auth, and after signing in you are back on the editor. `curl -i <URL>` gets 401.
    """
    assert owui.client().get(f"/excalidraw/view/{chat}").status_code == 401
    browser = owui.client(follow_redirects=False).get(
        f"/excalidraw/view/{chat}", headers={"accept": "text/html"}
    )
    assert browser.status_code == 302
    assert browser.headers["location"] == f"/auth?redirect=%2Fexcalidraw%2Fview%2F{chat}"


def test_the_page_is_only_for_people_who_can_write_to_the_chat(owui, chat):
    """Only someone who can write to the chat may open its editor. Without access, or with read
    access only, the answer is 404, which does not reveal that the chat exists.

    By hand: as a second user, open /excalidraw/view/<the first user's chat id>: 404. Give them
    read access to the chat: still 404. Give them write access: the editor opens.
    """
    bob = owui.add_user("Bob")
    assert owui.client(bob).get(f"/excalidraw/view/{chat}").status_code == 404
    owui.grant_chat(chat, bob, "read")
    assert owui.client(bob).get(f"/excalidraw/view/{chat}").status_code == 404
    owui.grant_chat(chat, bob, "write")
    assert owui.client(bob).get(f"/excalidraw/view/{chat}").status_code == 200


def test_the_page_carries_a_token_for_this_chat_and_is_never_cached(owui, ada, chat):
    """The editor page embeds a signed token for its chat (s.<expiry>.<signature>), has every
    placeholder filled in, and is sent with Cache-Control: no-store.

    By hand: open the editor with the browser's network tab open. The page's response headers
    include cache-control: no-store. View source: it has const token = "s.…", and no __TOKEN__
    or __VERSION__.
    """
    page = owui.client(ada).get(f"/excalidraw/view/{chat}")
    assert page.headers["cache-control"] == "no-store"
    assert re.search(r'const token = "s\.\d+\.[\w-]+";', page.text)
    assert "__TOKEN__" not in page.text and "__VERSION__" not in page.text


def test_the_token_lasts_as_long_as_the_valve_says(owui, ada, chat):
    """The SESSION_TOKEN_HOURS valve sets how long the page's token is good for.

    By hand: set the Excalidraw function's SESSION_TOKEN_HOURS valve to 2 and reload the editor.
    In its source, the number after s. in the token is a Unix time about two hours from now (`date
    -d @<number>`). (Not 1: code that ignored the valve for a fixed hour would pass.)
    """
    import time

    owui.set_valves("excalidraw", SESSION_TOKEN_HOURS=2)
    expiry = int(token_for(owui, ada, chat).split(".")[1])
    assert 7100 < expiry - time.time() <= 7200


# ---- the editor's API (token, not session) ----------------------------------------------


def test_the_api_serves_the_drawing_with_the_pages_token(owui, ada, chat):
    """The editor's API serves the drawing to whoever holds the page's token, without a session.
    It sends no CORS header: the editor is same-origin, since it needs iframe Sandbox Allow Same
    Origin. Asked again with since=<that version>, it answers that nothing changed.

    By hand: copy the token from the editor's source and run `curl -i
    '<host>/excalidraw/api/scenes/<chat id>?t=<token>'`: the elements and changed: true. Add
    `&since=<the version it returned>`: {"changed": false, ...}.
    """
    token = token_for(owui, ada, chat)
    api = owui.client()  # no session: the token is the access check
    got = api.get(f"/excalidraw/api/scenes/{chat}", params={"t": token})
    assert got.status_code == 200
    assert "access-control-allow-origin" not in got.headers
    assert got.json()["elements"] == [RECT] and got.json()["changed"] is True
    same = api.get(f"/excalidraw/api/scenes/{chat}", params={"t": token, "since": 1})
    assert same.json() == {"changed": False, "version": 1}


def test_the_api_refuses_a_missing_wrong_or_other_chats_token(owui, ada, chat):
    """Without a token, with a made-up one, or with another chat's token, the API answers 404.

    By hand: repeat the curl above without ?t=, with t=s.9999999999.x, and with the token from a
    second chat's editor page. Each one gets 404.
    """
    other = owui.add_chat(ada)
    api = owui.client()
    assert api.get(f"/excalidraw/api/scenes/{chat}").status_code == 404
    assert (
        api.get(f"/excalidraw/api/scenes/{chat}", params={"t": "s.9999999999.x"}).status_code == 404
    )
    other_token = token_for(owui, ada, other)
    assert api.get(f"/excalidraw/api/scenes/{chat}", params={"t": other_token}).status_code == 404


def test_the_editor_saves_the_users_edits_for_the_model_to_read(owui, ada, chat, model):
    """An edit made in the editor is saved into the chat (the next version, marked with the
    browser's id), and the model's read_excalidraw sees it.

    By hand: in the editor, drag the rectangle to the right and wait a moment. Reload the
    editor: it is still moved. Ask the model what the drawing looks like: it calls
    read_excalidraw and describes the new position.
    """
    token = token_for(owui, ada, chat)
    edited = [{**RECT, "x": 300}]
    saved = owui.client().post(
        f"/excalidraw/api/scenes/{chat}",
        params={"t": token},
        content=json.dumps({"client": "browser-1", "elements": edited}),
        headers={"content-type": "application/json"},
    )
    assert saved.json() == {"version": 2}
    stored = owui.chat(chat).meta["excalidraw"]
    assert stored["elements"] == edited and stored["writer"] == "browser-1"
    read = json.loads(model.call("read_excalidraw"))
    assert read["elements"][0]["x"] == 300


def save(owui, chat, token, elements, base, client="browser-1"):
    got = owui.client().post(
        f"/excalidraw/api/scenes/{chat}",
        params={"t": token},
        content=json.dumps({"client": client, "base": base, "elements": elements}),
        headers={"content-type": "application/json"},
    )
    assert got.status_code == 200, got.text
    return got.json()


def test_a_save_from_an_older_version_keeps_what_the_model_changed_since(owui, ada, chat, model):
    """The user edits while the model changes the drawing. The user's save, made from the version
    before the model's change, keeps the model's change, and the editor is sent the merged
    drawing to show.

    By hand: with the editor open, ask the model to add a circle and, before the reply ends,
    drag the rectangle. Once both are saved, the rectangle is where you left it and the circle
    is there too, also after a reload.
    """
    token = token_for(owui, ada, chat)
    circle = {"type": "ellipse", "id": "c", "x": 300, "y": 0, "width": 80, "height": 80}
    model.call("upsert_excalidraw_elements", elements=[circle])
    moved = {**RECT, "x": 50}
    reply = save(owui, chat, token, [moved], base=1)  # the editor still shows version 1
    assert reply == {"version": 3, "merged": True, "elements": [moved, circle]}
    assert owui.chat(chat).meta["excalidraw"]["elements"] == [moved, circle]


def test_a_shape_the_model_changed_or_removed_since_keeps_the_models_state(owui, ada, chat, model):
    """When the user's save and the model both touched elements since the editor's version, the
    model's state wins for the elements it changed or removed. The user's other edits and new
    elements are kept.

    By hand: hard to time: ask the model to delete the rectangle while you add a text in the
    editor. The rectangle stays deleted and your text is kept.
    """
    token = token_for(owui, ada, chat)
    model.call("delete_excalidraw_elements", ids=["a"])
    note = {"type": "text", "id": "n", "x": 0, "y": 200, "text": "note"}
    reply = save(owui, chat, token, [{**RECT, "x": 50}, note], base=1)
    assert reply["elements"] == [note]


def test_a_label_of_a_shape_the_model_removed_since_is_removed_with_it(owui, ada, chat, model):
    """The editor turns a shape's label into a text element of its own, with an id that the model
    never saw, and saves it. When the model removes the shape meanwhile, the save does not bring
    the label back as a text with no shape.

    By hand: ask the model to draw a box with a label, and then, at once, to delete the box. When
    the editor has saved the converted drawing in between, the label goes with the box: the
    drawing is empty, not a lone text.
    """
    token = token_for(owui, ada, chat)
    model.call("delete_excalidraw_elements", ids=["a"])
    label = {"type": "text", "id": "t", "containerId": "a", "x": 0, "y": 0, "text": "Label"}
    reply = save(owui, chat, token, [RECT, label], base=1)  # still made from version 1
    assert reply["elements"] == [] and owui.chat(chat).meta["excalidraw"]["elements"] == []


def test_a_label_of_a_shape_that_is_kept_stays(owui, ada, chat, model):
    """A label whose shape is in the drawing is kept by a save from an older version.

    By hand: draw a box with a label in the editor while the model adds a circle: the box, its
    label and the circle are all there after a reload.
    """
    token = token_for(owui, ada, chat)
    circle = {"type": "ellipse", "id": "c", "x": 0, "y": 0}
    model.call("upsert_excalidraw_elements", elements=[circle])
    label = {"type": "text", "id": "t", "containerId": "a", "x": 0, "y": 0, "text": "Label"}
    reply = save(owui, chat, token, [RECT, label], base=1)
    assert reply["elements"] == [RECT, label, circle]


def test_a_save_from_the_current_version_replaces_the_drawing(owui, ada, chat):
    """A save made from the version the server has replaces the drawing, including elements the
    user removed. A save that names no version, from an editor opened before this plugin
    version, does too.

    By hand: in the editor, delete the rectangle and draw a circle. Reload: only the circle.
    """
    token = token_for(owui, ada, chat)
    circle = {"type": "ellipse", "id": "c", "x": 0, "y": 0}
    assert save(owui, chat, token, [circle], base=1) == {"version": 2}
    assert save(owui, chat, token, [RECT], base=None) == {"version": 3}
    assert owui.chat(chat).meta["excalidraw"]["elements"] == [RECT]


def test_a_malformed_save_is_refused(owui, ada, chat):
    """A save that is not JSON, has no client, whose elements is not a list, or whose base is not a
    version number gets 400.

    By hand: `curl -i -X POST '<host>/excalidraw/api/scenes/<chat id>?t=<token>' -d 'not json'`:
    400. The same with `-d '{"elements": []}'`, `-d '{"client": "c", "elements": {}}'` and
    `-d '{"client": "c", "elements": [], "base": "1"}'`.
    """
    token = token_for(owui, ada, chat)
    for body in (
        "not json",
        '{"elements": []}',
        '{"client": "c", "elements": {}}',
        '{"client": "c", "elements": [], "base": "1"}',
    ):
        got = owui.client().post(
            f"/excalidraw/api/scenes/{chat}", params={"t": token}, content=body
        )
        assert got.status_code == 400, body

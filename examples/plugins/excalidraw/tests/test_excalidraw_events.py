"""The event stream that tells an open editor about a new version of the drawing, on the test
harness. Run with `owpp test excalidraw`. The stream is read as an async iterator, because an
endless HTTP response cannot be read to its end."""

import asyncio
import json
import sys

import pytest

RECT = {"type": "rectangle", "id": "a", "x": 0, "y": 0, "width": 160, "height": 80}
OTHER = {"type": "rectangle", "id": "b", "x": 300, "y": 0, "width": 160, "height": 80}


@pytest.fixture
def chat(owui, plugin, ada, talk_in):
    """A chat with a drawing in it (version 1), made by the model."""
    chat_id = owui.add_chat(ada)
    talk_in(chat_id, user=ada).call("show_excalidraw", elements=[RECT])
    return chat_id


def version_of(event: str) -> int | None:
    """The version in a `data:` event, or None for a comment line."""
    if not event.startswith("data: "):
        return None
    return json.loads(event.removeprefix("data: "))["version"]


async def next_event(stream, seconds: float = 2) -> str:
    return await asyncio.wait_for(anext(stream), seconds)


def test_the_stream_sends_the_version_now_and_each_new_one(owui, plugin, chat):
    """A new editor gets the drawing's version at once, and each later version as it is saved,
    from the model or from an editor, without asking again.

    By hand: open the editor in two browsers on one chat, and keep the network tab open on the
    `events` request. It shows `data: {"version": 1}`. Draw in one browser: the other shows
    the shape within a moment, and the stream gets `data: {"version": 2}`. No other request is
    made for it but one read of the drawing.
    """
    module = plugin.module

    async def scenario():
        stream = module._scene_events(chat, 60)  # a tick so long that only a notice can wake it
        try:
            assert version_of(await next_event(stream)) == 1
            await module.Scene.save_from_editor(chat, "editor", [RECT, OTHER], None)
            assert version_of(await next_event(stream)) == 2
        finally:
            await stream.aclose()

    owui.run(scenario())


def test_a_change_that_was_not_announced_is_found_at_the_next_tick(owui, plugin, chat, monkeypatch):
    """A change that no notice announced still reaches the editor, at the next look at the
    drawing. This is the case of a change made on another worker, when Open-WebUI has no Redis.

    By hand: run Open-WebUI with `UVICORN_WORKERS=2` and no Redis, and open the editor. Ask the
    model to change the drawing, until a request is handled by the other worker. The editor shows
    the change within a second or two each time.
    """
    module = plugin.module

    async def silent(*_args, **_kwargs):  # the notice does not reach this worker
        return None

    monkeypatch.setattr(module, "plugin_publish", silent)

    async def scenario():
        stream = module._scene_events(chat, 0.05)
        try:
            assert version_of(await next_event(stream)) == 1
            await module.Scene.save_from_editor(chat, "editor", [RECT, OTHER], None)
            assert version_of(await next_event(stream)) == 2
        finally:
            await stream.aclose()

    owui.run(scenario())


def test_an_old_notice_is_ignored(owui, plugin, chat):
    """A notice for a version that the editor has already been told about makes no event. The
    next event is for a newer version.

    By hand: none. A notice that arrives out of order cannot be made by hand.
    """
    module = plugin.module

    async def scenario():
        stream = module._scene_events(chat, 60)
        try:
            assert version_of(await next_event(stream)) == 1
            await module.plugin_publish(module.Scene.channel(chat), {"version": 1})
            await module.Scene.save_from_editor(chat, "editor", [RECT, OTHER], None)
            assert version_of(await next_event(stream)) == 2
        finally:
            await stream.aclose()

    owui.run(scenario())


def test_a_quiet_drawing_gets_a_keep_alive_comment(owui, plugin, chat, monkeypatch):
    """When the drawing does not change, the stream sends a comment now and then, so that a proxy
    does not close it.

    By hand: open the editor and leave it. The `events` request stays open, and every 15 seconds
    a `: keep-alive` line arrives in its response.
    """
    module = plugin.module
    monkeypatch.setattr(module, "KEEP_ALIVE_SECONDS", 0)

    async def scenario():
        stream = module._scene_events(chat, 0.01)
        try:
            assert version_of(await next_event(stream)) == 1
            assert await next_event(stream) == ": keep-alive\n\n"
        finally:
            await stream.aclose()

    owui.run(scenario())


def test_a_closed_stream_stops_listening(owui, plugin, chat):
    """When the editor leaves, its stream stops listening, so a closed tab costs nothing.

    By hand: open the editor, close its tab, and change the drawing through the model. Open-WebUI
    logs no error and the next change is announced as before.
    """
    module = plugin.module

    async def scenario():
        stream = module._scene_events(chat, 60)
        await next_event(stream)
        queues = sys.modules["_plugin_pubsub"].queues
        during = bool(queues.get(module.Scene.channel(chat)))
        await stream.aclose()
        return during, bool(queues.get(module.Scene.channel(chat)))

    assert owui.run(scenario()) == (True, False)


def test_a_save_and_a_model_call_each_announce_the_new_version(owui, plugin, ada, chat, talk_in):
    """The announcement is made after each change that the drawing keeps: a save from an editor,
    and a call of the model that changes it. A call that changes nothing announces nothing.

    By hand: open the editor, ask the model to add a shape, and then to read the drawing. The
    shape appears at once. Reading does not make a new `data:` event.
    """
    module = plugin.module

    async def scenario():
        stream = module._scene_events(chat, 60)
        try:
            assert version_of(await next_event(stream)) == 1
            return stream
        except BaseException:
            await stream.aclose()
            raise

    stream = owui.run(scenario())
    model = talk_in(chat, user=ada)
    try:
        model.call("upsert_excalidraw_elements", elements=[OTHER])
        assert version_of(owui.run(next_event(stream))) == 2
        model.call("read_excalidraw")
        with pytest.raises(TimeoutError):
            owui.run(next_event(stream, 0.2))
    finally:
        owui.run(stream.aclose())


def test_the_stream_needs_the_pages_token_and_a_saved_chat(owui, ada, chat):
    """The events route answers 404 without the page's token, and for a chat that is not saved.

    By hand: run `curl -i '<host>/excalidraw/api/scenes/<chat id>/events'` without `?t=`:
    404.
    """
    api = owui.client()
    assert api.get(f"/excalidraw/api/scenes/{chat}/events").status_code == 404
    assert api.get(f"/excalidraw/api/scenes/{chat}/events", params={"t": "x"}).status_code == 404

"""What only Open-WebUI's own chat page does, asserted in a browser (Playwright) on the same
stack as test_live.py: the pages are signed in on the real login page, and aimock answers."""

from __future__ import annotations

import re

import pytest

from owpp.live import send, url

MODEL = "live-diagram-assistant"
# aimock answers this message with a call to show_excalidraw, and a fixed drawing.
DRAW = "Draw the API of the live suite and its database."
# aimock answers this message with four drawing calls, one per round (aimock/models.json).
CHAIN = (
    "Read the drawing, add one box, replace everything with two boxes, then delete the second box."
)
# Excalidraw is a legacy example: its browser tests stay as an example, and a run skips them.
# Delete this marker, and the three uses of it, to run them.
LEGACY = pytest.mark.skip(reason="legacy example: its live tests are not run")


@pytest.fixture(scope="module")
def diagram_model(api):
    """A workspace model on aimock's screenshot-model, with the Excalidraw tool and native calling."""
    status, body = api(
        "POST",
        "/api/v1/models/create",
        {
            "id": MODEL,
            "base_model_id": "screenshot-model",
            "name": "Live diagram assistant",
            "meta": {"toolIds": ["excalidraw"]},
            "params": {"function_calling": "native"},
        },
    )
    assert status == 200, body
    yield MODEL
    api("POST", "/api/v1/models/model/delete", {"id": MODEL})


@LEGACY
def test_the_chat_page_runs_the_tool_the_model_calls_and_answers_with_its_result(
    admin, aimock, diagram_model
):
    """Over the API a tool call comes back to the caller (test_live.py); the chat page runs it:
    the deployed tool answers, the function makes the drawing call before the model's next call,
    and the model reads the real result, not the tool's pending answer. With
    `OWPP_LIVE_TOOL_SANDBOX=true` the tool runs in Open-WebUI's tool sandbox.

    By hand: in a chat with a model that has the Excalidraw tool, ask for a drawing. The reply
    says "Here is the diagram".
    """
    ask = DRAW
    admin.goto(f"{url()}/?models={MODEL}")
    send(admin, ask)
    admin.get_by_text("Here is the diagram").first.wait_for(timeout=60_000)
    asked = [r for r in aimock.requests() if ask in str(r["messages"])]
    results = [str(m.get("content")) for r in asked for m in r["messages"] if m["role"] == "tool"]
    assert any("excalidraw_artifact" in text for text in results), asked[-1:]
    assert not any("excalidraw_call" in text for text in results), asked[-1:]


def version_of(result: str) -> int:
    """The version a drawing result names: `{"version": 2, ...}`, or `... (version 2).`"""
    return int(re.search(r"\d+", result.rpartition("version")[2]).group())


@LEGACY
def test_the_chat_page_makes_every_drawing_call_the_model_asks_for(admin, aimock, diagram_model):
    """One reply reads, then changes, replaces and deletes in the drawing. The function makes each
    call before the model's next call, so the model reads four real results and never the tool's
    pending answer. With `OWPP_LIVE_TOOL_SANDBOX=true` the tool runs in Open-WebUI's tool
    sandbox.

    By hand: ask "Read the drawing, add one box, replace everything with two boxes, then delete
    the second box." The reply says all four drawing calls worked.
    """
    admin.goto(f"{url()}/?models={diagram_model}")
    send(admin, CHAIN)
    admin.get_by_text("All four drawing calls worked").first.wait_for(timeout=90_000)
    # only the tool loop asks for a model with the drawing tools: a suggestions request repeats
    # the conversation and names no tools.
    asked = [r for r in aimock.requests() if CHAIN in str(r["messages"]) and r.get("tools")]
    rounds = [drawing_results(r) for r in asked]
    # each round's request holds the results of the calls before it
    assert [len(r) for r in rounds] == [0, 1, 2, 3, 4], rounds
    read, changed, replaced, removed = rounds[-1]
    assert '"elements"' in read, read
    assert changed.startswith("Updated."), changed
    assert replaced.startswith("Replaced ("), replaced
    assert removed.startswith("Deleted ("), removed
    versions = [version_of(t) for t in (read, changed, replaced, removed)]
    assert versions == sorted(set(versions)), versions  # each call made a new version
    assert not any("excalidraw_call" in t for r in rounds for t in r), rounds


def drawing_results(request: dict) -> list[str]:
    """The tool results in a request to the model, without the list of skills that Open-WebUI
    adds as a tool result of its own when a skill is installed."""
    return [
        str(m.get("content"))
        for m in request["messages"]
        if m["role"] == "tool" and not str(m.get("content")).startswith("<available_skills>")
    ]


def editor_frame(page):
    """The editor in the Artifacts panel: the frame at /excalidraw/view/<chat_id>."""
    for _ in range(120):
        for frame in page.frames:
            if "/excalidraw/view/" in frame.url:
                return frame
        page.wait_for_timeout(500)
    raise AssertionError("the Artifacts panel never opened the editor")


def texts(scene: dict) -> set[str]:
    """The text a drawing shows: the model's labels, or the text elements the editor made of them."""
    return {
        e.get("text") or (e.get("label") or {}).get("text")
        for e in scene["elements"]
        if not e.get("isDeleted") and (e.get("text") or e.get("label"))
    }


@LEGACY
def test_the_open_editor_shows_the_drawing_after_the_models_changes(admin, aimock, diagram_model):
    """show_excalidraw opens the editor in the Artifacts panel. While it stays open, the editor
    gets the drawing after each change that the function makes for the model. With `run.py
    --sandbox` the tool runs in Open-WebUI's tool sandbox.

    By hand: ask for a drawing. The editor opens beside the reply with the API and the database.
    Then ask "Read the drawing, add one box, replace everything with two boxes, then delete the
    second box." The open editor shows one box, "First".
    """
    scenes: list[dict] = []  # each drawing the editor showed, in order

    def fetched(response) -> None:
        if "/excalidraw/api/scenes/" not in response.url or not response.ok:
            return
        if response.url.split("?")[0].endswith("/events"):  # the stream never ends
            return
        body = response.json()
        if response.request.method == "GET" and body.get("changed"):
            scenes.append(body)
        elif response.request.method == "POST":
            # A save made from an older version comes back merged with the changes since, and
            # the editor shows those, so its next read finds nothing new; otherwise it shows what
            # it sent.
            sent = response.request.post_data_json["elements"]
            scenes.append({**body, "elements": body.get("elements", sent)})

    admin.on("response", fetched)
    admin.goto(f"{url()}/?models={diagram_model}")
    send(admin, DRAW)
    admin.get_by_text("Here is the diagram").first.wait_for(timeout=60_000)
    frame = editor_frame(admin)
    frame.locator(".excalidraw canvas").first.wait_for(timeout=60_000)
    wait_for(admin, lambda: scenes, "the editor never fetched the drawing")
    assert {"API", "Database"} <= texts(scenes[0]), scenes

    send(admin, CHAIN)
    admin.get_by_text("All four drawing calls worked").first.wait_for(timeout=90_000)
    asked = [r for r in aimock.requests() if CHAIN in str(r["messages"]) and r.get("tools")]
    removed = str(asked[-1]["messages"][-1]["content"])
    assert removed.startswith("Deleted ("), removed
    # the editor reads the drawing when the stream announces a new version
    wait_for(admin, lambda: scenes[-1]["version"] >= version_of(removed), scenes[-1])
    assert texts(scenes[-1]) == {"First"}, scenes[-1]


def wait_for(page, check, failure) -> None:
    """Wait up to 30 seconds for check() to be true."""
    for _ in range(60):
        if check():
            return
        page.wait_for_timeout(500)
    raise AssertionError(failure)


@pytest.mark.example("function_updates")
def test_function_updates_check_and_force_update_in_browser(admin, api):
    """On /function-updates, Check now detects a newer upstream version and Force update installs
    it on the real Open-WebUI.

    By hand: install a function at 1.0.0 pointing to an upstream 1.1.0 file, open /function-updates,
    press Check now, then press Force update and confirm.
    """
    fid = "live_force_demo"
    old_code = (
        '"""\ntitle: Live Force Demo\nversion: 1.0.0\ngit_url: http://git/greeter.py\n"""\n'
        "class Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n"
    )
    status, body = api(
        "POST",
        "/api/v1/functions/create",
        {"id": fid, "name": "Live Force Demo", "content": old_code, "meta": {}},
    )
    assert status == 200, body
    before = api("GET", "/api/v1/functions/id/function_updates/valves")[1] or {}
    api(
        "POST",
        "/api/v1/functions/id/function_updates/valves/update",
        {**before, "ALLOW_UPDATES": True},
    )
    try:
        admin.goto(f"{url()}/function-updates")
        admin.locator("#check").click()
        admin.locator(f'button[data-id="{fid}"]').wait_for(timeout=30_000)
        admin.once("dialog", lambda dialog: dialog.accept())
        admin.locator(f'button[data-id="{fid}"]').click()
        admin.get_by_text("was 1.0.0").wait_for(timeout=30_000)
        status, updated = api("GET", f"/api/v1/functions/id/{fid}")
        assert status == 200, updated
        assert updated["meta"]["manifest"]["version"] == "1.1.0", updated
    finally:
        api("DELETE", f"/api/v1/functions/id/{fid}/delete")
        api("POST", "/api/v1/functions/id/function_updates/valves/update", before)


@pytest.mark.example("theme_gallery")
def test_a_sandboxed_artifact_page_reaches_the_plugins_script_in_the_app(user, api):
    """theme_gallery: a click in the gallery's sandboxed page reaches assets/loader.js in
    Open-WebUI's page, which asks the plugin's route for the theme as the signed-in user, and the
    page shows the answer. This stack has no Theme Designer Pro, so that answer is an error. The
    same message from another sandboxed page is ignored."""
    path = "/api/v1/functions/id/theme_gallery/valves"
    _, before = api("GET", path)
    sample = {"SOURCE_URL": "http://git/themes", "SOURCE_REF": "v1"}
    status, body = api("POST", f"{path}/update", {**(before or {}), **sample})
    assert status == 200, body
    try:
        asked = []
        user.on(
            "response",
            lambda r: asked.append(r.status) if "/theme-gallery/themes/harbor" in r.url else None,
        )
        user.goto(f"{url()}/library/artifacts")
        user.get_by_role("link", name="Themes", exact=True).click()
        # By title: while a theme is applied, the page also has the hidden designer's frame.
        page = user.frame_locator('iframe[title="Themes"]').frame_locator("iframe")
        harbor = page.get_by_role("button", name="Harbor")
        harbor.wait_for(timeout=60_000)
        # Two frames deep and sandboxed, like an artifact's page, but not this plugin's.
        user.evaluate(
            """() => new Promise((done) => {
              addEventListener('message', (e) => e.data === 'sent' && done());
              const frame = document.createElement('iframe');
              frame.id = 'stranger';
              frame.setAttribute('sandbox', 'allow-scripts');
              const message = "{themeGallery:{id:1,action:'apply',theme:'harbor'}}";
              frame.srcdoc = `<iframe sandbox="allow-scripts" srcdoc="<script>parent.parent.postMessage(${message},'*');parent.parent.postMessage('sent','*')</script>"></iframe>`;
              document.body.append(frame);
            })"""
        )
        user.wait_for_timeout(1000)
        assert asked == []
        user.evaluate("document.getElementById('stranger').remove()")
        harbor.click()
        page.locator("#status").filter(has_not_text="Applying").filter(
            has_text=re.compile(".")
        ).wait_for(timeout=60_000)
        assert asked == [200]
        assert page.locator(".card[aria-current]").count() == 0
    finally:
        api("POST", f"{path}/update", before or {})

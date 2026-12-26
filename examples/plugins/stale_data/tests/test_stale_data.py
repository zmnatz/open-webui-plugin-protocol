"""The Stale Data Dashboard on the test harness. Run with `owpp test stale_data`."""

import json
import re
import time
import uuid

import pytest

DAY = 86400
ID = "stale_data"


def ago(days: float) -> int:
    return int(time.time() - days * DAY)


@pytest.fixture(autouse=True)
def a_base_model(owui):
    """The instance has a model before the plugin loads: the helper is built on it."""
    owui.add_model("claude-sonnet-5")


@pytest.fixture
def started(owui, plugin):
    owui.startup()
    return plugin


@pytest.fixture
def ada(owui):
    return owui.add_user("Ada Lovelace")


@pytest.fixture
def bob(owui):
    return owui.add_user("Bob Kahn")


def insert(owui, *rows) -> None:
    from open_webui.internal.db import get_async_db_context

    async def go():
        async with get_async_db_context() as db:
            db.add_all(rows)
            await db.commit()

    owui.run(go())


def add_row(owui, table: str, user, title: str, days: float = 0, meta: dict | None = None) -> str:
    """A canvas or an artifact, last changed `days` ago. Both keep their times in nanoseconds."""
    from open_webui.models.artifacts import Artifact
    from open_webui.models.canvases import Canvas

    model = {"canvas": Canvas, "artifact": Artifact}[table]
    when = ago(days) * 10**9
    extra = {"data": {"files": [], "tools": []}} if table == "artifact" else {}
    row_id = str(uuid.uuid4())
    insert(
        owui,
        model(
            id=row_id,
            user_id=user.id,
            title=title,
            meta=meta,
            created_at=when,
            updated_at=when,
            **extra,
        ),
    )
    return row_id


def add_to_knowledge(owui, user, file_id: str) -> None:
    from open_webui.models.knowledge import Knowledge, KnowledgeFile

    now = int(time.time())
    insert(
        owui,
        Knowledge(
            id="kb", user_id=user.id, name="Docs", description="", created_at=now, updated_at=now
        ),
    )
    insert(
        owui,
        KnowledgeFile(
            id="kf",
            knowledge_id="kb",
            file_id=file_id,
            user_id=user.id,
            created_at=now,
            updated_at=now,
        ),
    )


def page(owui, user, path="/stale-data") -> str:
    got = owui.client(user).get(path)
    assert got.status_code == 200, got.text
    return got.text


def row_of(html: str, title: str) -> str:
    return next(row for row in html.split("<tr>") if title in row)


def press(owui, user, html: str, title: str, action: str):
    """What the page's Archive or Delete button does for the item: the call in its checkbox."""
    url = re.search(rf'data-{action}="([^"]+)"', row_of(html, title)).group(1)
    return owui.client(user).request({"archive": "POST", "delete": "DELETE"}[action], url)


def find(owui, user, **arguments) -> dict:
    return json.loads(owui.tool(ID).call("find_stale_data", user=user, **arguments))


# ---- who sees what ----------------------------------------------------------------------


def test_each_user_sees_only_their_own_data(owui, started, ada, bob):
    """The page lists the items of the signed-in user, and nobody else's. This is also true for
    an admin. Signed out, a client gets 401 (a browser is sent to sign in).

    By hand: open /stale-data as two users and as an admin. Each sees only their own old items.
    In a private window, the sign-in page opens.
    """
    owui.add_chat(ada, title="Ada's plans", updated_at=ago(60))
    owui.add_note(bob, title="Bob's note", updated_at=ago(60) * 10**9)
    owui.add_file(bob, filename="bob.pdf", created_at=ago(60))
    add_row(owui, "canvas", bob, "Bob's board", 60)
    assert owui.client().get("/stale-data").status_code == 401
    adas, bobs, admins = (page(owui, u) for u in (ada, bob, owui.admin))
    assert "Ada&#x27;s plans" in adas and "Bob" not in adas and "bob.pdf" not in adas
    assert "Bob&#x27;s note" in bobs and "bob.pdf" in bobs and "Bob&#x27;s board" in bobs
    assert "Ada" not in bobs
    assert "Ada" not in admins and "Bob" not in admins and "bob.pdf" not in admins


def test_a_new_path_moves_the_page(owui, started):
    """Changing DASHBOARD_PATH moves the page, and the old path goes back to Open-WebUI's web app.

    By hand: set DASHBOARD_PATH to /my/stale and save. /my/stale shows the page and /stale-data
    shows Open-WebUI.
    """
    owui.set_valves(ID, DASHBOARD_PATH="/my/stale")
    assert "Your stale data" in page(owui, owui.admin, "/my/stale")
    assert "<title>Open WebUI</title>" in owui.client(owui.admin).get("/stale-data").text


# ---- what it lists ----------------------------------------------------------------------


def test_it_lists_what_has_not_changed_for_a_while(owui, started, ada):
    """Chats, notes, files, canvases and artifacts that did not change for STALE_AFTER_DAYS (30)
    are listed, and each links to its page. Newer ones are not. Pinned and archived chats, and
    pinned notes, are marked.

    By hand: open /stale-data as a user with old and new items. Only the old ones are listed, a
    pinned one is marked, and each title opens the item.
    """
    from open_webui.models.pins import ResourcePin

    chat = owui.add_chat(ada, title="Old plans", updated_at=ago(60), pinned=True)
    owui.add_chat(ada, title="Put away", updated_at=ago(60), archived=True)
    note = owui.add_note(ada, title="Old note", updated_at=ago(60) * 10**9)
    insert(
        owui,
        ResourcePin(id="p", user_id=ada.id, resource_type="note", resource_id=note, created_at=1),
    )
    file = owui.add_file(ada, filename="old.pdf", size=2048, created_at=ago(60))
    canvas = add_row(owui, "canvas", ada, "Old board", 60)
    artifact = add_row(owui, "artifact", ada, "Old app", 60)
    owui.add_chat(ada, title="Fresh chat")
    owui.add_note(ada, title="Fresh note")
    owui.add_file(ada, filename="fresh.pdf")
    add_row(owui, "canvas", ada, "Fresh board")
    add_row(owui, "artifact", ada, "Fresh app", 29)
    html = page(owui, ada)
    assert "Fresh" not in html and "fresh.pdf" not in html
    for url in (
        f"/c/{chat}",
        f"/notes/{note}",
        f"/api/v1/files/{file}/content",
        f"/canvases/{canvas}",
        f"/artifacts/{artifact}",
    ):
        assert f'href="{url}"' in html
    assert "pinned" in row_of(html, "Old plans") and "pinned" in row_of(html, "Old note")
    assert "archived" in row_of(html, "Put away") and "pinned" not in row_of(html, "Old board")
    assert "2.0 KB" in row_of(html, "old.pdf") and "60 d" in row_of(html, "Old board")


def test_a_file_names_the_chats_that_use_it(owui, started, ada):
    """A file's row names and links the user's chats that use it.

    By hand: attach a file to a chat, and wait until it is stale (or open /stale-data?days=1 the
    next day). The file's row names the chat.
    """
    file = owui.add_file(ada, filename="report.csv", created_at=ago(60))
    chat = owui.add_chat(ada, title="Quarterly review", files=[file])
    row = row_of(page(owui, ada), "report.csv")
    assert "Quarterly review" in row and f'href="/c/{chat}"' in row


def test_what_is_in_use_or_a_plugins_is_left_out(owui, started, ada):
    """A file in a knowledge base is in use however old it is, and an artifact that a plugin
    installed would come back. The page and the tool list neither.

    By hand: open /stale-data as the user who fills a knowledge base. Its files are not listed.
    """
    file = owui.add_file(ada, filename="handbook.md", created_at=ago(400))
    add_to_knowledge(owui, ada, file)
    add_row(owui, "artifact", ada, "Installed app", 400, meta={"owpp": {"function": "x"}})
    html = page(owui, ada)
    assert "handbook.md" not in html and "Installed app" not in html
    assert not any(find(owui, ada)["totals"].values())


def test_the_age_is_a_valve_and_a_choice_on_the_page(owui, started, ada):
    """STALE_AFTER_DAYS sets the age, and `?days=` (the field at the top) sets another one for one
    visit. The page keeps its read of the valve for 5 seconds.

    By hand: with a chat from ten days ago, open /stale-data: it is not listed. Enter 7 and press
    Show: it is. Set STALE_AFTER_DAYS to 7, wait 5 seconds and open /stale-data: it is listed.
    """
    owui.add_chat(ada, title="Ten days old", updated_at=ago(10))
    assert "Ten days old" not in page(owui, ada)
    assert "Ten days old" in page(owui, ada, "/stale-data?days=7")
    owui.set_valves(ID, STALE_AFTER_DAYS=7)
    started.module._core_valves_cache.clear()  # the 5 seconds are over
    assert "Ten days old" in page(owui, ada)
    assert owui.client(ada).get("/stale-data?days=0").status_code == 422


def test_titles_are_shown_as_text(owui, started, ada):
    """A title cannot put HTML into the page, and one that looks like a placeholder of the page
    stays as it is.

    By hand: rename an old chat to <script>alert(1)</script>, and another to __DAYS__. The page
    shows both texts, and no alert opens.
    """
    owui.add_chat(ada, title='"><script>alert(1)</script>', updated_at=ago(60))
    owui.add_chat(ada, title="__DAYS__", updated_at=ago(60))
    html = page(owui, ada)
    assert "<script>alert(1)" not in html and "&lt;script&gt;alert(1)" in html
    assert ">__DAYS__</a>" in html


def test_with_nothing_stale_it_says_so(owui, started, ada):
    """With nothing stale, each section says so.

    By hand: open /stale-data as a new user: "No stale chats." and so on.
    """
    html = page(owui, ada)
    for kind in ("chats", "notes", "files", "canvases", "artifacts"):
        assert f"No stale {kind}." in html


# ---- what the buttons do ----------------------------------------------------------------


def test_delete_removes_an_item_of_each_kind(owui, started, ada, monkeypatch):
    """Delete calls Open-WebUI's own API as the user, for each selected item. The item is then
    gone from Open-WebUI.

    By hand: select an item of each kind and press Delete. A question says how many. Accept it:
    the items are gone from the page and from Open-WebUI. Cancel it: nothing changes.
    """
    from open_webui.retrieval.vector.async_client import ASYNC_VECTOR_DB_CLIENT

    async def no_collection(collection_name):
        return False

    # The harness has no vector store, where Open-WebUI looks for the file's embeddings.
    monkeypatch.setattr(ASYNC_VECTOR_DB_CLIENT, "has_collection", no_collection)
    owui.add_chat(ada, title="Old plans", updated_at=ago(60))
    owui.add_note(ada, title="Old note", updated_at=ago(60) * 10**9)
    path = owui.data_dir / "uploads" / "old.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("old")
    owui.add_file(ada, filename="old.txt", created_at=ago(60), path=str(path))
    add_row(owui, "canvas", ada, "Old board", 60)
    add_row(owui, "artifact", ada, "Old app", 60)
    html = page(owui, ada)
    for title in ("Old plans", "Old note", "old.txt", "Old board", "Old app"):
        got = press(owui, ada, html, title, "delete")
        assert got.status_code == 200, (title, got.text)
    after = page(owui, ada)
    assert "Old" not in after and "old.txt" not in after


def test_archive_is_only_for_chats_that_are_not_archived(owui, started, ada):
    """Archive puts a chat away with Open-WebUI's own API. That call switches between archived and
    not, so an archived chat does not offer it, and nothing but a chat does.

    By hand: select an old chat and press Archive. It moves to Settings > Archived Chats. Select
    an archived chat or a note alone: the Archive button stays off.
    """
    chat = owui.add_chat(ada, title="Old plans", updated_at=ago(60))
    owui.add_chat(ada, title="Put away", updated_at=ago(60), archived=True)
    owui.add_note(ada, title="Old note", updated_at=1)
    html = page(owui, ada)
    assert "data-archive" not in row_of(html, "Put away") + row_of(html, "Old note")
    assert press(owui, ada, html, "Old plans", "archive").status_code == 200
    assert owui.chat(chat).archived


# ---- the tool, the model and the prompts --------------------------------------------------


def test_the_tool_finds_the_users_own_stale_data(owui, started, ada, bob):
    """`find_stale_data` gives the user's own items by kind, the oldest first, with totals that
    also count what `limit` leaves out, and the space that the files take.

    By hand: in a chat with Stale Data Helper, ask "What have I not touched in the last three
    months?". It sums up your own items, and links them.
    """
    owui.add_chat(ada, title="Older", updated_at=ago(200))
    owui.add_chat(ada, title="Old", updated_at=ago(100))
    owui.add_file(ada, filename="big.zip", size=3 * 1024 * 1024, created_at=ago(100))
    owui.add_chat(bob, title="Bob's", updated_at=ago(100))
    found = find(owui, ada, older_than_days=90, limit=1)
    assert found["totals"] == {"chats": 2, "notes": 0, "files": 1, "canvases": 0, "artifacts": 0}
    assert [c["title"] for c in found["items"]["chats"]] == ["Older"]
    assert found["files_size"] == "3.0 MB"
    assert find(owui, ada, older_than_days=150)["totals"]["chats"] == 1
    assert list(find(owui, ada, kinds=["files"])["totals"]) == ["files"]
    assert "Unknown kinds: tabs" in find(owui, ada, kinds=["tabs"])["error"]


def test_the_tool_archives_only_the_users_own_chats(owui, started, ada, bob):
    """`archive_stale_chats` archives the chats it is given. It skips another user's chat, a
    pinned one, and one that is archived already, and says why.

    By hand: ask Stale Data Helper to archive a chat by name, and agree. The chat moves to
    Settings > Archived Chats. Ask again for the same chat: it stays there.
    """
    mine = owui.add_chat(ada, title="Old plans", updated_at=ago(60))
    pinned = owui.add_chat(ada, title="Keep", updated_at=ago(60), pinned=True)
    bobs = owui.add_chat(bob, title="Bob's", updated_at=ago(60))

    def archive(*ids):
        tool = owui.tool(ID)
        return json.loads(tool.call("archive_stale_chats", user=ada, chat_ids=list(ids)))

    result = archive(mine, mine, pinned, bobs)
    assert result["archived"] == [{"id": mine, "title": "Old plans"}]
    assert {s["id"]: s["reason"] for s in result["skipped"]} == {
        pinned: "pinned",
        bobs: "not one of your chats",
    }
    assert archive(mine)["skipped"][0]["reason"] == "already archived"
    assert owui.chat(mine).archived
    assert not owui.chat(bobs).archived and not owui.chat(pinned).archived


def test_the_tool_cannot_delete(owui, started):
    """The model can find items and archive chats. It has no call that deletes.

    By hand: ask Stale Data Helper to delete a chat. It sends you to the page.
    """
    names = {spec["name"] for spec in owui.tool(ID).specs}
    assert names == {"find_stale_data", "archive_stale_chats"}


def test_the_helper_comes_with_its_tool_and_prompts(owui, plugin):
    """The function installs the model Stale Data Helper with the tool attached, and three
    prompts. Every user can use them.

    By hand: as a user, choose Stale Data Helper in a new chat: it has the Stale Data tool. Type
    /stale in the message box: the three prompts are listed.
    """
    from open_webui.models.prompts import Prompts

    model = owui.models["stale-data-helper"]
    assert model.meta.model_dump()["toolIds"] == [ID]
    assert model.access_grants[0].principal_id == "*"
    prompts = {p.command.lstrip("/"): p for p in owui.run(Prompts.get_prompts())}
    assert {"stale-review", "stale-chats", "stale-files"} <= set(prompts)

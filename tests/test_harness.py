"""The test harness itself (owpp.testing.Harness): the parts plugins written elsewhere rely on,
beyond what the example plugins' own tests already exercise, and where owpp's copies of Open-WebUI
behaviour (the deploy adapter's fake, upgrade_source) are checked against the real one."""

from __future__ import annotations

import inspect
import json
import textwrap
from pathlib import Path

import pytest

from owpp.deploy import deploy
from owpp.sources import Sources
from owpp.testing import Harness
from owpp.testing.wheel import cache_dir

pytest_plugins = ["pytester"]


def plugin_folder(root: Path, code: str, manifest: str = "function:\n  title: Demo\n") -> Path:
    folder = root / "demo"
    folder.mkdir()
    (folder / "plugin.yaml").write_text(manifest)
    (folder / "function.py").write_text(textwrap.dedent(code))
    return folder


def test_a_loose_file_is_refused_with_the_command_that_makes_it_a_plugin(tmp_path):
    """owui.load() takes a plugin folder; a single .py says how to make one of it."""
    loose = tmp_path / "plugins" / "shout.py"
    loose.parent.mkdir()
    loose.write_text('"""\ntitle: Shout\n"""\nclass Filter:\n    pass\n')
    with Harness() as owui, pytest.raises(ValueError, match=r"owpp import .*shout\.py"):
        owui.load(loose)


def test_open_webuis_directories_are_the_harnesss():
    """DATA_DIR, UPLOAD_DIR, CACHE_DIR and FRONTEND_BUILD_DIR are real folders of the harness."""
    with Harness() as owui:
        from open_webui.config import CACHE_DIR, UPLOAD_DIR  # noqa: PLC0415
        from open_webui.env import DATA_DIR, FRONTEND_BUILD_DIR  # noqa: PLC0415

        for path in (DATA_DIR, UPLOAD_DIR, CACHE_DIR, FRONTEND_BUILD_DIR):
            assert Path(path).is_dir() and Path(path).is_relative_to(owui.data_dir)


def test_open_webui_is_the_pinned_version():
    """A plugin that reads Open-WebUI's version gets the pinned one."""
    from owpp.testing import pin

    with Harness():
        from open_webui.env import VERSION  # noqa: PLC0415

        assert VERSION == pin.VERSION


def test_each_harness_starts_from_open_webui_just_after_its_startup(tmp_path):
    """What one harness changed (a function, a user, config, a file in the data folder, a route)
    is gone in the next."""
    folder = plugin_folder(tmp_path, "class Filter:\n    pass\n")
    with Harness() as owui:
        owui.load(folder)
        owui.add_user("Ada")
        owui.config["webui.url"] = "https://chat.example"
        (owui.data_dir / "uploads" / "left.txt").write_text("x")
        owui.app.add_api_route("/left-behind", lambda: "x")
    with Harness() as owui:
        assert owui.functions == {}
        assert [u.name for u in owui.users.values()] == ["Admin"]
        assert "webui.url" not in owui.config or owui.config["webui.url"] != "https://chat.example"
        assert not (owui.data_dir / "uploads" / "left.txt").exists()
        assert "<title>Open WebUI</title>" in owui.client(owui.admin).get("/left-behind").text


def test_a_fresh_harness_is_a_new_open_webui(tmp_path):
    """`fresh=True` imports and starts Open-WebUI again: new modules and a new data folder, and
    a change a plugin made to an Open-WebUI module is gone."""
    with Harness() as owui:
        import open_webui.utils.misc as misc  # noqa: PLC0415

        misc.PATCHED_BY_A_PLUGIN = True
        before = owui.data_dir
    with Harness(fresh=True) as owui:
        import open_webui.utils.misc as misc  # noqa: PLC0415

        assert not hasattr(misc, "PATCHED_BY_A_PLUGIN") and owui.data_dir != before
        folder = plugin_folder(tmp_path, "class Filter:\n    pass\n")
        assert owui.load(folder).type == "filter"


@pytest.fixture
def kept_open_webui_code(monkeypatch):
    """Child processes use this run's copy of Open-WebUI's code. `pytester` gives them a home
    folder of their own, and without this each one downloads the code again."""
    monkeypatch.setenv("OWPP_CACHE_DIR", str(cache_dir()))


def test_the_fresh_open_webui_marker_gives_a_test_a_new_open_webui(kept_open_webui_code, pytester):
    pytester.makepyfile(
        """
        import pytest

        dirs = []

        def test_one(owui):
            dirs.append(owui.data_dir)

        @pytest.mark.fresh_open_webui
        def test_two(owui):
            assert owui.data_dir != dirs[0]
        """
    )
    # In a child process: an inline run puts sys.modules back afterwards, which would bring
    # back the Open-WebUI that the fresh one replaced.
    pytester.runpytest_subprocess("-p", "no:cacheprovider").assert_outcomes(passed=2)


def test_only_one_harness_is_open_at_a_time():
    with Harness(), pytest.raises(RuntimeError, match="another Harness is open"):
        Harness()


PINNED = "a" * 40
EVENT = "class Event:\n    async def event(self, *a, **k):\n        pass\n"


def recording_sources(calls: list) -> Sources:
    """Sources whose git holds an event function at every path, noting what was fetched."""

    def fetcher(git, ref, paths):
        calls.append((git, ref, tuple(paths)))
        return {p: EVENT for p in paths}

    return Sources(fetcher)


def source_folder(root: Path) -> Path:
    """A plugin whose function is taken from git."""
    folder = root / "upstream"
    folder.mkdir()
    (folder / "plugin.yaml").write_text(
        f"source:\n  git: https://example.com/repo.git\n  ref: {PINNED}\n  path: p\n"
        "function:\n  file: event.py\n"
    )
    return folder


def test_a_source_plugin_is_loaded_through_the_sources_the_harness_was_given(tmp_path):
    """Without `sources=`, load() fetches what a `source:` plugin takes from git, as the deploy
    does, through the harness's Sources: once for every harness that shares it. Closing a
    harness leaves that Sources open, for whoever made it."""
    calls = []
    folder = source_folder(tmp_path)
    with recording_sources(calls) as sources:
        for _ in range(2):
            with Harness(sources=sources) as owui:
                assert owui.load(folder).type == "event"
                owui.load(folder)
        assert not sources.closed
    assert calls == [("https://example.com/repo.git", PINNED, ("p/event.py",))]


def test_a_harness_given_no_sources_makes_its_own_and_closes_it():
    """A harness made without a Sources, as outside pytest, has one for as long as it is open."""
    with Harness() as owui:
        assert not owui.sources.closed
    assert owui.sources.closed


def test_what_stand_ins_do_not_hold_is_fetched_through_the_harnesss_sources(tmp_path):
    """A whole plugin from git whose upstream takes its function from another repository:
    `sources=` stands in for the upstream folder, and the other repository is read through the
    harness's Sources."""
    folder = tmp_path / "whole"
    folder.mkdir()
    (folder / "plugin.yaml").write_text(
        f"source:\n  git: https://example.com/repo.git\n  ref: {PINNED}\n  path: p\n"
        "  plugin: true\n"
    )
    stand_ins = {
        "plugin.yaml": f"source:\n  git: https://example.com/other.git\n  ref: {PINNED}\n"
        "function:\n  file: event.py\n"
    }
    calls = []
    with recording_sources(calls) as sources, Harness(sources=sources) as owui:
        assert owui.load(folder, sources=stand_ins).type == "event"
    assert calls == [("https://example.com/other.git", PINNED, ("event.py",))]


def test_caplog_works_in_the_first_test_that_starts_open_webui(kept_open_webui_code, pytester):
    """Open-WebUI removes every handler of the root logger when it starts, so whichever test
    started it saw no logs. In a process of its own, where Open-WebUI has not started yet."""
    pytester.makepyfile(
        """
        import logging

        from owpp.testing import Harness

        def test_logs(caplog):
            with Harness():
                logging.getLogger("owls").warning("hoot")
            assert caplog.text.count("hoot") == 1
        """
    )
    pytester.runpytest_subprocess().assert_outcomes(passed=1)


@pytest.mark.parametrize("workers", ["0", "2"])
def test_a_test_process_leaves_no_folder_in_the_temp_directory(
    kept_open_webui_code, pytester, workers
):
    """Open-WebUI's data folder and aimock's folder are gone when the process that made them
    ends: pytest's own, or each of xdist's workers. Python's temp directory is one of this
    test's, so other runs on this machine do not count; aimock's runner keeps the system's."""
    temp = pytester.mkdir("temp")
    pytester.makeconftest(f"import tempfile\n\ntempfile.tempdir = {str(temp)!r}\n")
    pytester.makepyfile(
        """
        import tempfile
        from pathlib import Path

        import pytest

        @pytest.mark.parametrize("n", [1, 2])
        def test_folders(owui, n):
            owui.model_reply = "blue"
            temp = Path(tempfile.gettempdir())
            assert list(temp.glob("owpp-open-webui-*")) and list(temp.glob("owpp-aimock-*"))
        """
    )
    # `--dist each` runs the tests in every worker, so both start an Open-WebUI.
    dist = ["--dist", "each", "-n", workers] if workers != "0" else []
    result = pytester.runpytest_subprocess(*dist)
    result.assert_outcomes(passed=2 * max(1, int(workers)))
    assert [p.name for p in temp.glob("owpp-*")] == []


def test_a_fresh_open_webui_leaves_no_folder_of_the_one_it_replaced(kept_open_webui_code, pytester):
    """`fresh=True` stops the old Open-WebUI and its aimock: their folders go at once."""
    temp = pytester.mkdir("temp")
    pytester.makeconftest(f"import tempfile\n\ntempfile.tempdir = {str(temp)!r}\n")
    pytester.makepyfile(
        """
        import tempfile
        from pathlib import Path

        from owpp.testing import Harness

        def test_folders():
            with Harness() as owui:
                owui.model_reply = "blue"
            with Harness(fresh=True) as owui:
                left = [p.resolve() for p in Path(tempfile.gettempdir()).glob("owpp-*")]
                assert left == [owui.data_dir]
        """
    )
    pytester.runpytest_subprocess().assert_outcomes(passed=1)


@pytest.fixture
def open_webui_started():
    """This process's Open-WebUI, started. Ask for it before `pytester`: pytester puts
    sys.modules back when the test ends, and an Open-WebUI first imported inside it is then gone
    for the tests after this one."""
    Harness().close()


def test_the_owui_fixture_gives_every_harness_the_sessions_sources(open_webui_started, pytester):
    """The pytest plugin owns one Sources for the session: each test's `owui` is built with it,
    and it is closed when the session ends."""
    pytester.makepyfile(
        """
        seen = []

        def test_one(owui):
            seen.append(owui.sources)

        def test_two(owui):
            assert owui.sources is seen[0] and not owui.sources.closed
        """
    )
    run = pytester.inline_run()
    run.assertoutcome(passed=2)
    module = run.getcalls("pytest_collection_modifyitems")[0].items[0].module
    assert module.seen[0].closed


def test_an_event_can_be_about_something_other_than_a_function(tmp_path):
    """Open-WebUI sends events about users and models too (`user.deleted`, `model.updated`), with
    that thing as the subject. `emit` takes the subject itself for those; a plain id is still a
    function. A function switched off gets no events, but for its own `enabling`."""
    folder = plugin_folder(
        tmp_path,
        """
        SEEN = []


        class Event:
            async def event(self, event, __event_name__=None, **kwargs):
                SEEN.append((__event_name__, event["subject"]))
        """,
    )
    with Harness() as owui:
        plugin = owui.load(folder, active=False)  # deployed (switched on), then switched off
        seen = plugin.module.SEEN
        seen.clear()
        owui.emit("user.deleted", {"type": "user", "id": "u1"})  # switched off: not sent
        assert seen == []
        owui.enable("demo")  # Open-WebUI sends it function.enabling first
        assert seen[0] == ("function.enabling", {"type": "function", "id": "demo"})
        owui.emit("user.deleted", {"type": "user", "id": "u1"})
        assert seen[-1] == ("user.deleted", {"type": "user", "id": "u1"})


def test_open_webuis_model_is_aimock():
    """Open-WebUI's own chat completion reaches the harness's model, aimock, over the OpenAI
    API: it answers `owui.model_reply`, streamed or not, and `owui.completions` holds each
    request as Open-WebUI sent it. `mock-model` is served, and `serve_model` adds another."""
    with Harness() as owui:
        from open_webui.utils.chat import generate_chat_completion  # noqa: PLC0415

        owui.model_reply = "blue"
        user = owui.admin.model
        asked = {"model": "mock-model", "messages": [{"role": "user", "content": "a colour?"}]}
        reply = owui.run(generate_chat_completion(owui.request(owui.admin), asked, user))
        assert reply["choices"][0]["message"]["content"] == "blue"
        (sent,) = owui.completions
        assert sent["model"] == "mock-model" and sent["messages"][-1]["content"] == "a colour?"
        with pytest.raises(Exception, match="Model not found"):
            owui.run(
                generate_chat_completion(owui.request(owui.admin), {**asked, "model": "x"}, user)
            )
        owui.serve_model("x")
        reply = owui.run(
            generate_chat_completion(owui.request(owui.admin), {**asked, "model": "x"}, user)
        )
        assert reply["choices"][0]["message"]["content"] == "blue"

        async def streamed():
            response = await generate_chat_completion(
                owui.request(owui.admin), {**asked, "stream": True}, user
            )
            return b"".join([chunk async for chunk in response.body_iterator]).decode()

        events = [line[6:] for line in owui.run(streamed()).splitlines() if line[6:7] == "{"]
        text = "".join(
            choice["delta"].get("content") or ""
            for event in map(json.loads, events)
            for choice in event.get("choices", [])
        )
        assert text == "blue"


SHOUT = """
SEEN = {}


class Filter:
    def inlet(self, body, __model__=None, __event_call__=None):
        SEEN["model"] = __model__["id"]
        SEEN["can_ask_the_user"] = __event_call__ is not None
        body["messages"][-1]["content"] = body["messages"][-1]["content"].upper()
        return body

    def outlet(self, body):
        SEEN["outlet"] = True
        return body
"""


def test_send_runs_open_webuis_chat_pipeline(tmp_path):
    """`owui.send` is a chat request as the browser sends it: Open-WebUI runs the global
    filter's inlet, asks the model (aimock) and runs the outlet."""
    folder = plugin_folder(tmp_path, SHOUT, manifest="function:\n  title: Shout\n  global: true\n")
    with Harness() as owui:
        plugin = owui.load(folder)
        owui.model_reply = "hi"
        reply = owui.send(owui.add_user("Ada"), "hello")
        assert reply["choices"][0]["message"]["content"] == "hi"
        assert owui.completions[-1]["messages"][-1]["content"] == "HELLO"
        assert plugin.module.SEEN == {
            "model": "mock-model",
            "can_ask_the_user": True,
            "outlet": True,
        }


def test_a_direct_call_gets_the_arguments_open_webuis_chat_middleware_gives(tmp_path):
    """Drift guard: `plugin.call` builds the `__name__` arguments itself, from the list that
    Open-WebUI's chat middleware gives filters. If a new Open-WebUI adds or drops one, this
    fails: update `Harness._chat_params`."""
    folder = plugin_folder(tmp_path, SHOUT, manifest="function:\n  title: Shout\n  global: true\n")
    with Harness() as owui:
        import open_webui.utils.filter as filters  # noqa: PLC0415

        owui.load(folder)
        seen = {}
        real = filters.process_filter_functions

        async def capture(*args, **kwargs):
            bound = inspect.signature(real).bind(*args, **kwargs)
            seen.setdefault(bound.arguments["filter_type"], set(bound.arguments["extra_params"]))
            return await real(*args, **kwargs)

        filters.process_filter_functions = capture
        import open_webui.utils.middleware as middleware  # noqa: PLC0415

        before = middleware.process_filter_functions
        middleware.process_filter_functions = capture
        try:
            owui.send(owui.add_user("Ada"), "hello")
        finally:
            filters.process_filter_functions = real
            middleware.process_filter_functions = before
        assert set(owui._chat_params(None, None, "mock-model")) == seen["inlet"]


def test_a_users_token_has_the_claims_of_open_webuis_own_sign_in():
    """Drift guard: `add_user` makes a session token itself, with the claims Open-WebUI's sign-in
    puts in one. If a new Open-WebUI changes them, this fails: update `Harness.add_user`."""
    from owpp.testing.harness import PASSWORD

    with Harness() as owui:
        from open_webui.utils.auth import decode_token  # noqa: PLC0415

        ada = owui.add_user("Ada")
        signed_in = owui.client().post(
            "/api/v1/auths/signin", json={"email": ada.email, "password": PASSWORD}
        )
        assert signed_in.status_code == 200, signed_in.text
        varying = {"exp", "iat", "jti"}
        real = set(decode_token(signed_in.json()["token"])) - varying
        assert set(decode_token(ada.token)) - varying == real


def test_a_plugins_requirements_are_recorded_not_installed(tmp_path):
    folder = plugin_folder(
        tmp_path,
        "class Filter:\n    pass\n",
        manifest="function:\n  title: Demo\n  requirements: some-package\n",
    )
    with Harness() as owui:
        owui.load(folder)
        assert "some-package" in owui.requirements


def test_a_package_open_webuis_slim_set_lacks_is_named_with_its_pin(tmp_path):
    """A plugin that imports a package the slim set does not install is told which one to add,
    at the version the full Open-WebUI pins."""
    folder = plugin_folder(tmp_path, "import sentence_transformers\n\nclass Filter:\n    pass\n")
    with Harness() as owui, pytest.raises(ModuleNotFoundError, match=r"sentence-transformers=="):
        owui.load(folder)


UPSTREAM_FILTER = '''"""
title: Upstream Filter
description: Reads its settings from config.
"""

from utils.misc import get_last_user_message_item


class Filter:
    def inlet(self, body):
        return {**body, "last": get_last_user_message_item(body["messages"])}
'''


def test_a_function_is_stored_as_the_deploy_adapters_fake_stores_it(tmp_path, open_webui):
    """The same plugin, deployed to the adapter's in-memory fake and loaded into the harness, is
    the same row in both: the meta a deploy writes (the ownership marker, the description with
    its note, the commit of the git source, `requires:`) beside the header Open-WebUI adds as
    `manifest`, and the code with its imports rewritten as Open-WebUI rewrites them on save."""
    folder = tmp_path / "plugins" / "demo"
    folder.mkdir(parents=True)
    (folder / "plugin.yaml").write_text(
        f"source:\n  git: https://example.com/repo.git\n  ref: {PINNED}\n  path: p\n"
        "function:\n  file: filter.py\n  global: true\n"
        "requires:\n  iframe_sandbox_allow_same_origin: true\n"
    )
    fake = open_webui()
    with Sources(lambda git, ref, paths: {p: UPSTREAM_FILTER for p in paths}) as sources:
        deploy(*fake.options(folder.parent, sources=sources))
        with Harness(sources=sources) as owui:
            plugin = owui.load(folder)
            row = plugin.row.model_dump()
            assert plugin.inlet({"messages": [{"role": "user", "content": "hi"}]})["last"]
    deployed = fake.state["demo"]
    assert {key: row[key] for key in deployed} == deployed
    assert deployed["meta"]["sources"] == {"https://example.com/repo.git p": PINNED}
    assert deployed["meta"]["requires"] == {"iframe_sandbox_allow_same_origin": True}
    assert "from open_webui.utils.misc import" in deployed["content"]


def test_a_filters_request_hook_runs_as_open_webui_runs_it(tmp_path):
    """`plugin.call("request", body)` goes through Open-WebUI's process_filter_function, as
    each call to the model does: the user's valves are in `__user__["valves"]`, and the hook
    gets the chat id in `__metadata__`."""
    code = textwrap.dedent(
        """
        from pydantic import BaseModel


        class Filter:
            class UserValves(BaseModel):
                TONE: str = "plain"

            async def request(self, body: dict, __user__: dict, __metadata__: dict) -> dict:
                tone = __user__["valves"].TONE
                return {**body, "seen": [tone, __metadata__["chat_id"]]}
        """
    )
    with Harness() as owui:
        plugin = owui.load(plugin_folder(tmp_path, code))
        body = plugin.call("request", {"messages": []}, chat_id="c1")
    assert body["seen"] == ["plain", "c1"]


def test_owpps_upgrade_source_is_open_webuis():
    """The deploy adapter's fake rewrites imports with owpp's copy of Open-WebUI's
    `upgrade_source`: it gives what the real one gives."""
    from owpp.openwebui import upgrade_source

    with Harness():
        from open_webui.utils.plugin import upgrade_source as real  # noqa: PLC0415

        code = "from utils.a import b\nfrom apps.c import d\nfrom main import e\nfrom config import f\n"
        assert upgrade_source(code) == real(code)
        assert upgrade_source(real(code)) == real(code)
        code2 = "class Filter:\n    def inlet(self, body):\n        return body\n"
        assert upgrade_source(code2) == real(code2)


def test_a_connection_left_holding_the_write_lock_does_not_block_the_next_harness():
    """A connection that a test never returned (a task cancelled in mid write) is rolled back:
    the next harness can reset the database."""
    from sqlalchemy import text

    with Harness() as owui:
        from open_webui.internal.db import async_engine  # noqa: PLC0415

        async def write_and_keep():
            conn = await async_engine.connect()
            await conn.execute(text("DELETE FROM knowledge_file"))  # takes the write lock
            return conn

        leaked = owui.run(write_and_keep())  # noqa: F841  (kept, so nothing collects it)
    with Harness() as owui:
        assert [u.name for u in owui.users.values()] == ["Admin"]


def test_an_event_sink_a_plugin_added_is_gone_in_the_next_harness():
    """A plugin runtime adds an event sink to Open-WebUI. Without a reset, the sink of a function
    from an earlier test would still sync that function's old data when an event names its id."""
    with Harness() as owui:
        from open_webui.events import EVENT_SINKS  # noqa: PLC0415

        before = list(EVENT_SINKS)
        EVENT_SINKS.append(object())
        assert owui is not None
    with Harness():
        assert EVENT_SINKS == before  # noqa: SIM300


def test_adding_data_waits_for_a_background_task_to_leave_the_database(monkeypatch):
    """A background task starts a transaction right after Open-WebUI saved the file, before the
    harness sets its `created_at`. The task needs the event loop to finish, so the harness must
    write on that loop too: else SQLite gives up with "database is locked" (#325)."""
    import asyncio
    import time

    from sqlalchemy import text

    with Harness() as owui:
        from open_webui.internal.db import async_engine  # noqa: PLC0415
        from open_webui.models.files import Files  # noqa: PLC0415

        insert, background = Files.insert_new_file, []

        async def insert_then_busy(*args, **kwargs):
            saved, writing = await insert(*args, **kwargs), asyncio.Event()

            async def write():
                async with async_engine.begin() as db:
                    await db.execute(text("DELETE FROM knowledge_file"))  # takes the write lock
                    writing.set()
                    await asyncio.to_thread(time.sleep, 0.3)

            background.append(asyncio.create_task(write()))
            await writing.wait()
            return saved

        monkeypatch.setattr(Files, "insert_new_file", insert_then_busy)
        file = owui.add_file(owui.admin, created_at=1234)
        assert owui.run(Files.get_file_by_id(file)).created_at == 1234
        owui.run(asyncio.wait_for(background[0], 5))


def test_closing_does_not_wait_for_a_cancelled_tasks_slow_goodbye():
    """A cancelled chat tells its agent, and waits seconds for an answer. The task that would
    bring the answer is cancelled too, so closing cancels the wait as well. A short cleanup still
    runs to its end."""
    import asyncio
    import time

    cleaned = []

    async def chat(goodbye):
        try:
            await asyncio.sleep(3600)
        finally:
            await asyncio.sleep(goodbye)
            cleaned.append(goodbye)

    with Harness() as owui:

        async def start():
            tasks = [asyncio.create_task(chat(goodbye)) for goodbye in (0.05, 30)]
            await asyncio.sleep(0)
            return tasks

        tasks = owui.run(start())
        closing = time.monotonic()
    assert time.monotonic() - closing < 5
    assert all(task.done() for task in tasks)
    assert cleaned == [0.05]


def test_a_reset_waits_for_open_webuis_own_tasks_to_leave_the_database():
    """Open-WebUI's scheduler polls the database, and a reset that starts in the middle of its
    transaction would wait for a lock that only the event loop, stopped meanwhile, can release."""
    import asyncio
    import time

    from sqlalchemy import text

    from owpp.testing.harness import runtime

    with Harness():
        rt = runtime()
    from open_webui.internal.db import async_engine

    async def started_poll():
        writing = asyncio.Event()

        async def poll():
            async with async_engine.begin() as db:
                await db.execute(text("DELETE FROM knowledge_file"))
                writing.set()
                await asyncio.to_thread(time.sleep, 0.2)
            await asyncio.sleep(3600)

        task = asyncio.create_task(poll())
        await writing.wait()
        return task

    task = rt.loop.run_until_complete(started_poll())
    rt._tasks.add(task)  # one of Open-WebUI's own, which a reset leaves running
    rt._held.clear()  # opened during the startup, before the harness watched the connections
    try:
        rt.reset()
        assert not task.done()
    finally:
        rt._tasks.discard(task)
        rt.stop_tasks()


BACKGROUND = """
    import asyncio

    from owpp.lib import PluginEvents, on, plugin_background

    gate, done = asyncio.Event(), []

    class Event(PluginEvents):
        @on("user.deleted")
        async def work(self, event):
            plugin_background(self.job(event["subject"]["id"]))

        async def job(self, name):
            await gate.wait()
            await asyncio.sleep(0.2)
            done.append(name)
"""


@pytest.fixture
def background(tmp_path):
    """A harness with two background jobs of a plugin, which wait for `gate`."""
    folder = plugin_folder(
        tmp_path, BACKGROUND, "function:\n  title: Demo\ninclude: [events, jobs]\n"
    )
    with Harness() as owui:
        plugin = owui.load(folder)
        assert owui.jobs == set()
        for name in ("a", "b"):
            owui.emit("user.deleted", {"type": "user", "id": name})
        assert len(owui.jobs) == 2 and plugin.module.done == []
        yield owui, plugin.module


def test_settle_waits_for_the_background_jobs_of_the_plugins(background):
    """`owui.run()` returns while a job sleeps. `owui.settle()` waits for its end, and says which
    jobs did not end in time."""
    owui, module = background
    with pytest.raises(TimeoutError, match=r"0\.1 seconds.*Event\.job"):
        owui.settle(0.1)
    module.gate.set()
    owui.settle()
    assert sorted(module.done) == ["a", "b"] and owui.jobs == set()


def test_until_runs_open_webui_until_something_is_true(background):
    """It returns what the check gives, and fails when that stays false."""
    owui, module = background
    with pytest.raises(AssertionError, match=r"0\.1 seconds"):
        owui.until(lambda: module.done, 0.1)
    module.gate.set()
    assert owui.until(lambda: module.done) is module.done

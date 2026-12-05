"""Tests for parts of the built-in libraries in src/owpp/runtime/lib/ that the real Open-WebUI
cannot give on demand: the jobs library's Redis claims (the test harness has no Redis), and
code that needs no Open-WebUI. The routes and static libraries are tested on the real
Open-WebUI in test_routes_and_static.py. Run by pytest."""

import asyncio
import json
import pathlib
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from owpp.flatten import strip_relative_imports
from owpp.layout import fill

LIB = pathlib.Path(__file__).resolve().parent.parent / "src" / "owpp" / "runtime" / "lib"
HEX = "0123456789abcdef0123456789abcdef"


def lib_text(name, placeholder=None, data=None):
    """A library's text as the bundler inlines it: no relative imports, its data filled in."""
    text = strip_relative_imports((LIB / f"{name}.py").read_text(), f"{name}.py")
    return fill(text, placeholder, json.dumps(json.dumps(data))) if placeholder else text


def load(name, module_name):
    text = lib_text(name, "__JOBS_DATA__", {"sync_every_minutes": 60})
    # Every bundle has the identity library first.
    text = lib_text("plugin_identity") + "\n" + text
    if name in ("plugin_routes", "plugin_jobs", "plugin_static"):
        text = lib_text("plugin_core") + "\n" + text  # the bundler adds core ahead of these
    if name == "plugin_jobs":  # and the events library, which the sync mixin is built on
        text = lib_text("plugin_events") + "\n" + text
    module = types.ModuleType(module_name)
    sys.modules[module_name] = module
    exec(compile(text, str(LIB / f"{name}.py"), "exec"), module.__dict__)
    return module


class JsonServer:
    """A local stand-in for a sync's source: records the Authorization header it got."""

    def __init__(self, body, status=200, delay=0):
        self.seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.server.seen.append(self.headers.get("Authorization"))
                if delay:
                    time.sleep(delay)
                payload = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.seen = self.seen
        threading.Thread(
            target=self.httpd.serve_forever,
            kwargs={"poll_interval": 0.01},
            daemon=True,
        ).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.httpd.shutdown()
        self.httpd.server_close()


class JsonFetchLib(unittest.TestCase):
    def setUp(self):
        self.lib = load("plugin_json_fetch", "function_demo_" + HEX)

    def test_it_returns_json_and_sends_a_bearer_only_when_given(self):
        with JsonServer({"ok": True}) as server:
            self.assertEqual(asyncio.run(self.lib.plugin_fetch_json(server.url)), {"ok": True})
            self.assertEqual(server.seen, [None])
            asyncio.run(self.lib.plugin_fetch_json(server.url, key="secret"))
            self.assertEqual(server.seen, [None, "Bearer secret"])

    def test_a_non_ok_answer_is_logged_with_its_status_and_raises(self):
        with (
            JsonServer({"detail": "bad key"}, status=401) as server,
            self.assertLogs(level="ERROR") as logs,
            self.assertRaisesRegex(RuntimeError, "HTTP 401"),
        ):
            asyncio.run(self.lib.plugin_fetch_json(server.url, key="wrong"))
        self.assertIn("HTTP 401", "\n".join(logs.output))

    def test_the_timeout_applies(self):
        with (
            JsonServer({"ok": True}, delay=0.2) as server,
            self.assertRaises((asyncio.TimeoutError, TimeoutError)),
        ):
            asyncio.run(self.lib.plugin_fetch_json(server.url, timeout=0.05))


class IdentityLib(unittest.TestCase):
    def setUp(self):
        self.saved = {
            name: sys.modules.get(name)
            for name in ("open_webui", "open_webui.utils", "open_webui.utils.json_codec")
        }
        for name in self.saved:
            sys.modules[name] = types.ModuleType(name)
        sys.modules["open_webui.utils.json_codec"].JSONCodec = object

    def tearDown(self):
        for name, module in self.saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def test_a_function_and_a_tool_know_their_id_and_kind(self):
        for name, kind, id in (
            (f"function_demo_{HEX}", "function", "demo"),
            (f"tool_demo_{HEX}", "tool", "demo"),
            ("function_old_style", "function", "old_style"),
        ):
            lib = load("plugin_identity", name)
            self.assertEqual((lib.PLUGIN_KIND, lib.PLUGIN_ID), (kind, id))
            self.assertEqual(lib.PLUGIN_FUNCTION_ID, id if kind == "function" else None)
            self.assertEqual(lib.PLUGIN_TOOL_ID, id if kind == "tool" else None)
            shared = load("shared_assets", name)
            # The vendored protocol's key is the kind and id, joined as it writes them.
            self.assertEqual(shared.ASSET_KEY, f"{kind}_{id}")
            if kind == "function":
                live = load("live_reload", name)
                self.assertEqual(live.RELOAD_FUNCTION_ID, lib.PLUGIN_FUNCTION_ID)

    def test_outside_open_webui_the_identity_is_unknown(self):
        lib = load("plugin_identity", "not_an_open_webui_module")
        self.assertEqual(
            (lib.PLUGIN_KIND, lib.PLUGIN_ID, lib.PLUGIN_FUNCTION_ID, lib.PLUGIN_TOOL_ID),
            (None, None, None, None),
        )
        self.assertEqual(
            load("shared_assets", "not_an_open_webui_module").ASSET_KEY, "not_an_open_webui_module"
        )


class ManagedLib(unittest.TestCase):
    def setUp(self):
        self.lib = load("plugin_managed", "function_demo_" + HEX)

    def test_no_owned_id_is_a_no_op(self):
        plan = self.lib.managed_plan(["a", "b"], ["a", "c"], set())
        self.assertEqual(plan.keep, ("a", "b"))
        self.assertEqual((plan.add, plan.replace, plan.remove, plan.blocked), ((), (), (), ()))

    def test_it_keeps_adds_replaces_and_removes_by_ownership(self):
        plan = self.lib.managed_plan(["a", "b", "manual"], ["a", "c"], {"a", "b"}, prune=True)
        self.assertEqual(plan.keep, ("manual",))
        self.assertEqual(plan.add, ("c",))
        self.assertEqual(plan.replace, ("a",))
        self.assertEqual(plan.remove, ("b",))
        self.assertEqual(plan.blocked, ())

    def test_without_pruning_an_owned_entry_that_is_gone_keeps(self):
        plan = self.lib.managed_plan(["a", "b"], ["a"], {"a", "b"}, prune=False)
        self.assertEqual((plan.keep, plan.replace, plan.remove), (("b",), ("a",), ()))

    def test_an_entry_not_ours_blocks_a_collision_unless_taken_over(self):
        kept = self.lib.managed_plan(["a", "manual"], ["a", "manual", "new"], {"a"})
        self.assertEqual(kept.keep, ("manual",))
        self.assertEqual(kept.blocked, ("manual",))
        self.assertEqual(kept.replace, ("a",))
        self.assertEqual(kept.add, ("new",))

        adopted = self.lib.managed_plan(
            ["a", "manual"], ["a", "manual", "new"], {"a"}, take_over=True
        )
        self.assertEqual(adopted.keep, ())
        self.assertEqual(adopted.blocked, ())
        self.assertEqual(adopted.replace, ("a", "manual"))
        self.assertEqual(adopted.add, ("new",))


class JobsLib(unittest.TestCase):
    def setUp(self):
        self.name = f"function_jobs_{HEX}"
        self.lib = load("plugin_jobs", self.name)
        self.active = {"on": True}
        active = self.active

        class Functions:
            @staticmethod
            async def get_function_by_id(i):
                return types.SimpleNamespace(is_active=active["on"])

        self.saved = {
            k: sys.modules.get(k)
            for k in ("open_webui", "open_webui.models", "open_webui.models.functions")
        }
        for name, attrs in {
            "open_webui": {},
            "open_webui.models": {},
            "open_webui.models.functions": {"Functions": Functions},
        }.items():
            m = types.ModuleType(name)
            m.__dict__.update(attrs)
            sys.modules[name] = m

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        for k in [k for k in sys.modules if k.startswith("_plugin_jobs_")]:
            del sys.modules[k]

    def test_claim_is_granted_once_per_ttl_and_can_be_undone(self):
        async def run():
            self.assertTrue(await self.lib.plugin_claim("k", 60))
            self.assertFalse(await self.lib.plugin_claim("k", 60))
            await self.lib.plugin_unclaim("k")
            self.assertTrue(await self.lib.plugin_claim("k", 60))

        asyncio.run(run())

    def test_spawn_runs_one_job_at_a_time_and_reports_the_skipped_one(self):
        log = []

        async def run():
            gate = asyncio.Event()

            async def slow():
                log.append("slow start")
                await gate.wait()
                log.append("slow end")

            async def other():
                log.append("other")

            first = self.lib.plugin_spawn("a", slow)
            await asyncio.sleep(0.01)
            second = self.lib.plugin_spawn("b", other, on_skip=lambda: log.append("skipped"))
            await second
            gate.set()
            await first

        asyncio.run(run())
        self.assertEqual(log, ["slow start", "skipped", "slow end"])

    def test_every_repeats_replaces_an_earlier_loop_and_stops_when_disabled(self):
        runs = []

        async def run():
            async def job():
                runs.append(1)

            # claim ttl is 90% of the period, so use a period the sleep outlasts
            self.lib.plugin_every("tick", 1.2, job, first_after=0.01)
            await asyncio.sleep(0.05)
            self.assertEqual(len(runs), 1)
            replaced = self.lib.plugin_every("tick", 1.2, job, first_after=10)
            await asyncio.sleep(0.05)
            self.assertEqual(len(self.lib._jobs_state().loops), 1)  # not doubled
            replaced.cancel()
            self.lib._jobs_state().claims.clear()
            self.active["on"] = False
            task = self.lib.plugin_every("tick", 0.05, job, first_after=0.01)
            await asyncio.wait_for(task, 1)  # ends by itself: the function is disabled

        asyncio.run(run())
        self.assertEqual(len(runs), 1)

    def test_a_failing_job_does_not_stop_the_loop(self):
        runs = []

        async def run():
            async def job():
                runs.append(1)
                raise RuntimeError("boom")

            async def always(key, ttl):  # the real claim lasts at least a second
                return True

            self.lib.plugin_claim = always
            self.lib.plugin_every("tick", 0.05, job, first_after=0.01)
            await asyncio.sleep(0.25)
            self.lib.plugin_stop_jobs()

        asyncio.run(run())
        self.assertGreaterEqual(len(runs), 2)

    def test_sync_runs_on_startup_and_on_this_functions_enable_and_valves_only(self):
        lib, calls = self.lib, []
        lib.plugin_every = lambda *args, **kwargs: None
        lib.plugin_stop_jobs = lambda: None

        class Ev(lib.PluginScheduledSync):
            def __init__(self):
                self.valves = types.SimpleNamespace(ENABLE=True, SYNC_INTERVAL_MINUTES=0)

            async def sync(self):
                calls.append(1)

        async def fire(name, event):
            await Ev().event(event, name, "me")

        for name, event, runs in (
            ("system.startup.completed", {}, True),
            ("function.enable_started", {"subject": {"id": "me"}}, True),
            ("function.valves_updated", {}, True),  # no subject: all functions
            ("function.valves_updated", {"subject": {"id": "other"}}, False),
            ("function.enable_started", {"subject": {"id": "other"}}, False),
            ("chat.created", {}, False),
        ):
            before = len(calls)
            asyncio.run(fire(name, event))
            self.assertEqual(len(calls) - before, 1 if runs else 0, (name, event))

    def test_the_mixin_names_its_owner_and_allows_a_subclass_to_override_it(self):
        class Ev(self.lib.PluginScheduledSync):
            def __init__(self):
                self.valves = types.SimpleNamespace(ENABLE=True, SYNC_INTERVAL_MINUTES=0)

            async def sync(self):
                pass

        self.assertEqual(Ev().owner, "jobs")  # the module name in load(): function_jobs_<hex>

        class Sub(Ev):
            @property
            def owner(self):
                return "mine"

        self.assertEqual(Sub().owner, "mine")

    def test_scheduled_sync_mixin_syncs_on_lifecycle_events_and_stops_when_disabled(self):
        calls, spawned = [], []
        lib = self.lib
        lib.plugin_every = lambda name, seconds, factory, first_after=None: spawned.append(
            (name, seconds)
        )
        lib.plugin_stop_jobs = lambda: spawned.append("stopped")

        class Ev(lib.PluginScheduledSync):
            def __init__(self, enable=True, minutes=60):
                self.valves = types.SimpleNamespace(ENABLE=enable, SYNC_INTERVAL_MINUTES=minutes)

            async def sync(self):
                calls.append(1)

        async def run():
            await Ev().event({}, "system.startup.completed", "me")
            await Ev().event({}, "chat.created", "me")  # not a sync event
            await Ev(minutes=0).event({}, "function.enable_started", "me")
            await Ev(enable=False).event({}, "system.startup.completed", "me")

        asyncio.run(run())
        self.assertEqual(len(calls), 2)
        self.assertEqual(spawned, [("sync", 3600), "stopped", "stopped"])

    def test_stored_valves_are_read_fresh_and_unknown_keys_ignored(self):
        stored = {"A": 2, "junk": 1}

        class Functions:
            @staticmethod
            async def get_function_valves_by_id(i):
                return stored

        sys.modules["open_webui.models.functions"].Functions = Functions

        class Valves:
            def __init__(self, A=1, **ignored):
                self.A = A

        self.assertEqual(asyncio.run(self.lib.plugin_stored_valves(Valves)).A, 2)
        stored.clear()
        self.assertEqual(asyncio.run(self.lib.plugin_stored_valves(Valves)).A, 1)


class ChatDataLib(unittest.TestCase):
    def setUp(self):
        self.lib = load("plugin_chat_data", f"function_chat_{HEX}")

    def tearDown(self):
        sys.modules.pop("_plugin_chat_data", None)

    def test_a_temporary_chat_keeps_values_in_memory_per_key(self):
        async def run():
            self.assertIsNone(await self.lib.plugin_chat_read("local:1", "a"))
            await self.lib.plugin_chat_write("local:1", {"n": 1}, "a")
            await self.lib.plugin_chat_write("local:1", {"n": 2}, "b")
            self.assertEqual(await self.lib.plugin_chat_read("local:1", "a"), {"n": 1})
            self.assertEqual(await self.lib.plugin_chat_read("local:1", "b"), {"n": 2})
            self.assertIsNone(await self.lib.plugin_chat_read("local:2", "a"))

        asyncio.run(run())

    def test_two_copies_of_the_library_share_one_store(self):
        other = load("plugin_chat_data", f"tool_chat_{HEX}")  # e.g. the tool's bundle
        asyncio.run(self.lib.plugin_chat_write("local:1", [1], "k"))
        self.assertEqual(asyncio.run(other.plugin_chat_read("local:1", "k")), [1])

    def test_update_is_serialised_and_none_keeps_the_value(self):
        async def run():
            def bump(current, is_new):
                return {"n": (current or {"n": 0})["n"] + 1}

            async def slow(current, is_new):
                await asyncio.sleep(0.01)
                return bump(current, is_new)

            await asyncio.gather(
                *[self.lib.plugin_chat_update("local:1", slow, "k") for _ in range(5)]
            )
            self.assertEqual(await self.lib.plugin_chat_read("local:1", "k"), {"n": 5})
            self.assertEqual(
                await self.lib.plugin_chat_update("local:1", lambda c, n: None, "k"), {"n": 5}
            )
            self.assertEqual(
                await self.lib.plugin_chat_update(
                    "local:9", lambda c, n: None, "k", default={"d": 1}
                ),
                {"d": 1},
            )
            seen = []
            await self.lib.plugin_chat_update(
                "local:9", lambda c, n: seen.append((c, n)), "k", default={"d": 1}
            )
            self.assertEqual(seen, [({"d": 1}, True)])

        asyncio.run(run())

    def test_keys_must_be_plain_identifiers(self):
        for bad in ("", "a-b", "a'b", "a.b", "1a", None, "x" * 65):
            with self.assertRaises(ValueError, msg=repr(bad)):
                asyncio.run(self.lib.plugin_chat_read("local:1", bad))
        asyncio.run(self.lib.plugin_chat_read("local:1", "ok_1"))

    def _stub_db(self, dialect, rows, rowcount=1):
        executed = []

        class Result:
            def __init__(self, row=None):
                self.row, self.rowcount = row, rowcount

            def one_or_none(self):
                return self.row

        class Session:
            def get_bind(self):
                return types.SimpleNamespace(dialect=types.SimpleNamespace(name=dialect))

            async def execute(self, statement, params=None):
                executed.append((str(statement), params))
                return Result(rows.pop(0) if rows else None)

            async def commit(self):
                executed.append(("commit", None))

        class Ctx:
            async def __aenter__(self):
                return Session()

            async def __aexit__(self, *a):
                return False

        class Select:
            def filter_by(self, **kw):
                return "SELECT"

        chat = types.SimpleNamespace(__tablename__="chat", meta="meta_col")
        mods = {
            "open_webui": {},
            "open_webui.internal": {},
            "open_webui.internal.db": {"get_async_db_context": lambda: Ctx()},
            "open_webui.models": {},
            "open_webui.models.chats": {"Chat": chat},
            "sqlalchemy": {
                "select": lambda *a: Select(),
                "text": lambda s: s,
                "update": lambda *a: Select(),
            },
        }
        saved = {k: sys.modules.get(k) for k in mods}
        for name, attrs in mods.items():
            m = types.ModuleType(name)
            m.__dict__.update(attrs)
            sys.modules[name] = m

        def restore():
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

        self.addCleanup(restore)
        return executed

    def test_read_returns_the_key_from_meta_and_raises_when_the_chat_is_missing(self):
        self._stub_db("sqlite", [({"k": {"v": 1}, "other": 2},), ('{"k": 3}',), None])
        self.assertEqual(asyncio.run(self.lib.plugin_chat_read("c1", "k")), {"v": 1})
        self.assertEqual(
            asyncio.run(self.lib.plugin_chat_read("c1", "k")), 3
        )  # meta stored as a string
        with self.assertRaises(self.lib.ChatNotSaved):
            asyncio.run(self.lib.plugin_chat_read("c1", "k"))

    def test_write_sets_only_its_key_per_dialect_and_reports_a_missing_chat(self):
        ran = self._stub_db("sqlite", [])
        asyncio.run(self.lib.plugin_chat_write("c1", {"v": 1}, "k"))
        sql, params = ran[0]
        self.assertIn("json_set(COALESCE(meta, '{}'), '$.k', json(:v)", sql)
        self.assertEqual((params["v"], params["id"]), ('{"v": 1}', "c1"))
        self.assertNotIn("updated_at", sql)
        ran = self._stub_db("postgresql", [])
        asyncio.run(self.lib.plugin_chat_write("c1", {"v": 1}, "k"))
        self.assertIn("jsonb_build_object('k'", ran[0][0])
        self._stub_db("sqlite", [], rowcount=0)
        with self.assertRaises(self.lib.ChatNotSaved):
            asyncio.run(self.lib.plugin_chat_write("c1", {"v": 1}, "k"))


class ChatDataOnSqlite(unittest.TestCase):
    """The chat data library on a real SQLite database, with a chat table shaped like
    Open-WebUI's. A write that does not take the library's lock stands for a write from
    another process (another uvicorn worker or replica)."""

    def setUp(self):
        self.lib = load("plugin_chat_data", f"function_chat_{HEX}")
        self.addCleanup(sys.modules.pop, "_plugin_chat_data", None)
        self.db = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory())) / "webui.db"

    def run_db(self, test, chats=None):
        """Runs `test()` with Open-WebUI's db session and Chat model in place, after saving
        `chats` (id: meta)."""
        from sqlalchemy import JSON, Column, String
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import declarative_base

        Base = declarative_base()

        class Chat(Base):
            __tablename__ = "chat"
            id = Column(String, primary_key=True)
            meta = Column(JSON, server_default="{}")

        async def go():
            engine = create_async_engine(f"sqlite+aiosqlite:///{self.db}")
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with AsyncSession(engine) as session:
                session.add_all(Chat(id=i, meta=m) for i, m in (chats or {}).items())
                await session.commit()

            def get_async_db_context():
                return AsyncSession(engine)

            mods = {
                "open_webui": {},
                "open_webui.internal": {},
                "open_webui.internal.db": {"get_async_db_context": get_async_db_context},
                "open_webui.models": {},
                "open_webui.models.chats": {"Chat": Chat},
            }
            saved = {k: sys.modules.get(k) for k in mods}
            for name, attrs in mods.items():
                m = types.ModuleType(name)
                m.__dict__.update(attrs)
                sys.modules[name] = m
            try:
                return await test()
            finally:
                for k, v in saved.items():
                    if v is None:
                        sys.modules.pop(k, None)
                    else:
                        sys.modules[k] = v
                await engine.dispose()

        return asyncio.run(go())

    def test_an_update_retries_when_another_process_writes_during_its_change(self):
        lib = self.lib
        other_wrote = []

        async def add(current, is_new):
            if not other_wrote:  # another process saves while this change runs
                other_wrote.append(True)
                await lib.plugin_chat_write("c1", {"items": [*current["items"], "theirs"]}, "k")
            return {"items": [*current["items"], "mine"]}

        async def test():
            await lib.plugin_chat_write("c1", {"items": []}, "k")
            result = await lib.plugin_chat_update("c1", add, "k")
            return result, await lib.plugin_chat_read("c1", "k")

        result, saved = self.run_db(test, {"c1": {"tags": ["x"]}})
        self.assertEqual(result, {"items": ["theirs", "mine"]})
        self.assertEqual(saved, {"items": ["theirs", "mine"]})

    def test_an_update_that_loses_every_race_raises_after_ten_tries(self):
        lib = self.lib
        runs = []

        async def always_beaten(current, is_new):
            runs.append(current)
            await lib.plugin_chat_write("c1", len(runs), "k")  # another process, each time
            return "mine"

        async def test():
            with self.assertRaises(lib.ChatDataConflict):
                await lib.plugin_chat_update("c1", always_beaten, "k")
            return await lib.plugin_chat_read("c1", "k")

        self.assertEqual(self.run_db(test, {"c1": {}}), 10)
        self.assertEqual(len(runs), 10)

    def test_the_revision_leaves_the_value_and_open_webuis_meta_as_they_were(self):
        lib = self.lib

        async def test():
            await lib.plugin_chat_update("c1", lambda c, n: {"n": 1}, "k")
            with self.assertRaises(ValueError):  # the revisions' own key
                await lib.plugin_chat_write("c1", 1, "owpp_rev")
            return await lib.plugin_chat_read("c1", "k"), await lib.plugin_chat_read("c1", "tags")

        self.assertEqual(self.run_db(test, {"c1": {"tags": ["x"]}}), ({"n": 1}, ["x"]))


class TemplatesLib(unittest.TestCase):
    FILES = {
        "page.html": {"content": "<p>__TOKEN__</p>\n"},
        "img/b.bin": {"content": "/wA=", "encoding": "base64"},
    }

    def setUp(self):

        src = lib_text("plugin_templates", "__TEMPLATES_DATA__", self.FILES)
        self.module = types.ModuleType("templates_demo")
        exec(compile(src, "plugin_templates.py", "exec"), self.module.__dict__)

    def test_text_for_a_template_and_bytes_for_a_binary_one(self):
        self.assertEqual(self.module.plugin_template_text("page.html"), "<p>__TOKEN__</p>\n")
        self.assertEqual(self.module.plugin_template_bytes("img/b.bin"), b"\xff\x00")
        self.assertEqual(self.module.plugin_template_files(), ["img/b.bin", "page.html"])

    def test_a_missing_file_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            self.module.plugin_template_text("nope.html")

    def test_nothing_is_served(self):
        self.assertFalse(hasattr(self.module, "plugin_mount"))
        self.assertFalse(hasattr(self.module, "plugin_static_serve"))


class PluginConfigTests(unittest.TestCase):
    def load(self, data):
        # the bundler adds core (plugin_env) ahead of the config library
        src = lib_text("plugin_core") + "\n" + lib_text("plugin_config", "__CONFIG_DATA__", data)
        module = types.ModuleType("config_demo")
        exec(compile(src, "plugin_config.py", "exec"), module.__dict__)
        return module

    def test_mappings_merge_and_everything_else_is_replaced(self):
        module = self.load({"a": {"x": 1}, "list": [3], "n": 2})
        merged = module.plugin_config({"a": {"y": 2}, "list": [1, 2], "n": 1, "kept": True})
        self.assertEqual(merged, {"a": {"y": 2, "x": 1}, "list": [3], "n": 2, "kept": True})

    def test_a_scalar_over_a_mapping_and_the_reverse_replace(self):
        module = self.load({"a": 5, "b": {"x": 1}})
        self.assertEqual(module.plugin_config({"a": {"y": 2}, "b": 7}), {"a": 5, "b": {"x": 1}})

    def test_neither_the_defaults_nor_the_embedded_data_are_shared_with_callers(self):
        module = self.load({"a": {"x": [1]}})
        defaults = {"d": {"k": 1}}
        first = module.plugin_config(defaults)
        first["a"]["x"].append(2)
        first["d"]["k"] = 9
        self.assertEqual(defaults, {"d": {"k": 1}})
        self.assertEqual(module.plugin_config(defaults), {"a": {"x": [1]}, "d": {"k": 1}})

    def test_no_defaults_is_just_the_file(self):
        self.assertEqual(self.load({"a": 1}).plugin_config(), {"a": 1})


if __name__ == "__main__":
    unittest.main()

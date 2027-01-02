"""@on(...) event handlers: how they dispatch at runtime, and what `owpp check` refuses."""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

import pytest
from conftest import FN, running

from owpp.errors import OwppError
from owpp.events import LEGACY_EVENTS
from owpp.layout import without_guide

EVENTS = f"{FN}include: [events]\n"


def load(tmp_path, code):
    return running(tmp_path / "demo", {"plugin.yaml": EVENTS, "function.py": code})


def fire(event_class, name, event=None, **extra):
    asyncio.run(event_class().event(event, __event_name__=name, **extra))


def about(function_id):
    return {"subject": {"id": function_id}}


class TestDispatch:
    CODE = """
calls = []

class Event(PluginEvents):
    @on("system.startup.completed")
    async def started(self):
        calls.append("started")

    @on("function.updated", "function.valves_updated")
    def changed(self):
        calls.append("changed")

    @on("function.deleted")
    def other(self):
        calls.append("deleted")
"""

    def test_each_event_goes_to_its_handler_only(self, tmp_path):
        ns = load(tmp_path, self.CODE)
        fire(ns["Event"], "system.startup.completed")  # an async handler
        fire(ns["Event"], "function.valves_updated")  # a sync one
        fire(ns["Event"], "function.updated")
        fire(ns["Event"], "chat.created")  # nobody listens
        fire(ns["Event"], "something.else.entirely")
        fire(ns["Event"], "function.deleted")
        assert ns["calls"] == ["started", "changed", "changed", "deleted"]

    def test_a_handler_takes_the_arguments_it_names(self, tmp_path, stand_ins):
        stand_ins({"open_webui.main": {"app": "the-app"}})
        ns = load(
            tmp_path,
            """
seen = {}

class Event(PluginEvents):
    @on("function.updated")
    def nothing(self):
        seen["nothing"] = True

    @on("function.updated")
    def some(self, event, name):
        seen["some"] = (event, name)

    @on("function.updated")
    async def all(self, event, name, id, app, request):
        seen["all"] = (event, name, id, app, request)
""",
        )
        fire(ns["Event"], "function.updated", {"k": 1}, __id__="demo", __request__=None)
        assert ns["seen"]["nothing"] is True
        assert ns["seen"]["some"] == ({"k": 1}, "function.updated")
        assert ns["seen"]["all"] == ({"k": 1}, "function.updated", "demo", "the-app", None)

    def test_the_app_comes_from_the_argument_then_the_request(self, tmp_path):
        """And the function's id, when nobody gives it, from the module's name."""
        ns = load(
            tmp_path,
            "got = []\n\nclass Event(PluginEvents):\n    @on('function.updated')\n"
            "    def h(self, app, id):\n        got.append((app, id))\n",
        )
        fire(ns["Event"], "function.updated", __app__="from-arg")
        fire(ns["Event"], "function.updated", __request__=SimpleNamespace(app="from-request"))
        assert ns["got"] == [("from-arg", "demo"), ("from-request", "demo")]


class TestOwn:
    CODE = """
calls = []

class Event(PluginEvents):
    @on("function.updated", "system.startup.completed", own=True)
    def mine(self):
        calls.append("own")

    @on("function.updated")
    def anyones(self):
        calls.append("any")
"""

    @pytest.mark.parametrize(
        "name, event, extra, calls",
        [
            ("function.updated", about("someone_else"), {}, ["any"]),
            ("function.updated", about("demo"), {}, ["own", "any"]),
            ("function.updated", None, {}, ["own", "any"]),
            ("system.startup.completed", None, {}, ["own"]),  # startup has no subject
            # An id that is given wins over the one in the module's name.
            ("function.updated", about("renamed"), {"__id__": "renamed"}, ["own", "any"]),
        ],
    )
    def test_own_ignores_events_about_other_functions(self, tmp_path, name, event, extra, calls):
        ns = load(tmp_path, self.CODE)
        fire(ns["Event"], name, event, **extra)
        assert ns["calls"] == calls


class TestHandlersAndClasses:
    def test_several_handlers_for_one_event_all_run_in_order(self, tmp_path):
        ns = load(
            tmp_path,
            "calls = []\n\nclass Event(PluginEvents):\n"
            "    @on('function.updated')\n    def a(self):\n        calls.append('a')\n"
            "    @on('function.updated')\n    def b(self):\n        calls.append('b')\n",
        )
        fire(ns["Event"], "function.updated")
        assert ns["calls"] == ["a", "b"]

    def test_stacked_decorators_register_each(self, tmp_path):
        ns = load(
            tmp_path,
            "calls = []\n\nclass Event(PluginEvents):\n"
            "    @on('function.updated')\n    @on('function.deleted', own=True)\n    def h(self, name):\n        calls.append(name)\n",
        )
        fire(ns["Event"], "function.updated")
        fire(ns["Event"], "function.deleted", about("other"))  # own: skipped
        fire(ns["Event"], "function.deleted", about("demo"))
        assert ns["calls"] == ["function.updated", "function.deleted"]

    def test_a_subclass_inherits_and_adds_handlers(self, tmp_path):
        ns = load(
            tmp_path,
            "calls = []\n\nclass Base(PluginEvents):\n    @on('function.updated')\n    def a(self):\n        calls.append('base')\n"
            "class Event(Base):\n    @on('function.updated')\n    def b(self):\n        calls.append('sub')\n",
        )
        fire(ns["Event"], "function.updated")
        assert ns["calls"] == ["base", "sub"]

    def test_a_class_without_handlers(self, tmp_path):
        """An event, and nothing after the mixin, are no error. `on` takes names as strings."""
        ns = load(tmp_path, "class Event(PluginEvents):\n    pass\n")
        fire(ns["Event"], "function.updated")
        assert not hasattr(ns["Event"](), "valves")
        for args in ((), (1,), ("ok", None)):
            with pytest.raises(TypeError):
                ns["on"](*args)


class TestOneHandlerFailing:
    CODE = """
calls = []

class Parent:
    async def event(self, event=None, **kwargs):
        calls.append("parent")

class Event(PluginEvents, Parent):
    @on("function.updated")
    def broken(self):
        raise RuntimeError("boom")

    @on("function.updated")
    def fine(self):
        calls.append("fine")
"""

    def test_it_does_not_stop_the_other_handlers_or_the_next_mixin(self, tmp_path, caplog):
        ns = load(tmp_path, self.CODE)
        with caplog.at_level(logging.ERROR):
            fire(ns["Event"], "function.updated")
        assert ns["calls"] == ["fine", "parent"]
        assert any(
            "handler broken for function.updated failed" in r.getMessage() for r in caplog.records
        )


class TestChaining:
    def test_it_passes_the_event_on_to_the_next_mixin(self, tmp_path):
        ns = load(
            tmp_path,
            """
seen = []

class Parent:
    async def event(self, event=None, __event_name__=None, __id__=None, __app__=None, **kwargs):
        seen.append((event, __event_name__, __id__, __app__, sorted(kwargs)))

class Event(PluginEvents, Parent):
    pass
""",
        )
        fire(
            ns["Event"], "function.updated", {"x": 1}, __id__="d", __app__="app", __request__="req"
        )
        assert ns["seen"] == [({"x": 1}, "function.updated", "d", "app", ["__request__"])]

    def test_a_subclass_that_overrides_event_calls_super(self, tmp_path):
        ns = load(
            tmp_path,
            """
calls = []

class Event(PluginEvents):
    @on("function.updated")
    def h(self):
        calls.append("handler")

    async def event(self, event=None, __event_name__=None, **kwargs):
        calls.append("mine")
        await super().event(event, __event_name__=__event_name__, **kwargs)
""",
        )
        fire(ns["Event"], "function.updated")
        assert ns["calls"] == ["mine", "handler"]


def listens(name, base="PluginEvents", above=""):
    """A function with one handler. `name` is the code inside `@on(...)`."""
    library = base.split(",")[0]
    lib = "on" if base == "object" else f"{library}, on"
    return (
        f"from owpp.lib import {lib}\n\n{above}\n\nclass Event({base}):\n"
        f"    @on({name})\n    def h(self):\n        pass\n"
    )


class TestWhatOwppCheckRefuses:
    @pytest.mark.parametrize(
        ("name", "suggestion"),
        [
            ("function.valve_updated", "function.valves_updated"),
            ("system.startup.complete", "system.startup.completed"),
            *LEGACY_EVENTS.items(),
            ("config.banner.updated", "config.banners.updated"),
        ],
    )
    def test_a_typo_of_a_known_event_is_refused_with_a_suggestion(self, bundled, name, suggestion):
        with pytest.raises(OwppError, match=f"did you mean '{suggestion}'"):
            bundled(EVENTS, {"function.py": listens(repr(name))})

    @pytest.mark.parametrize(
        "code, message",
        [
            *[
                (listens(repr(name)), "is not an event name")
                for name in (
                    "Function.updated",
                    "startup",
                    "function updated",
                    "function.",
                    ".updated",
                    "function..x",
                )
            ],
            (
                listens("name_from_somewhere()"),
                "written as strings or module-level string constants",
            ),
            (
                listens("UPDATED", above="UPDATED = 'function.updatd'"),
                "did you mean 'function.updated'",
            ),
            (listens(""), "needs an event name"),
            (
                listens("'function.updated'", base="object"),
                r"does not inherit PluginEvents.*class Event\(PluginEvents\)",
            ),
        ],
    )
    def test_a_handler_that_cannot_work_is_refused(self, bundled, code, message):
        with pytest.raises(OwppError, match=message):
            bundled(EVENTS, {"function.py": code})

    @pytest.mark.parametrize(
        "code",
        [
            # Plausible events that owpp does not list.
            listens("'function.created'"),
            listens("'model.created'"),
            listens("'config.models.updated'"),
            listens("'file.created'"),
            # Close to a renamed event, and no typo of it.
            listens("'chat.deleted'"),
            listens("'file.deleted'"),
            listens("'feedback.deleted'"),
            listens("UPDATED", above="UPDATED = 'function.updated'"),
            listens("'function.updated'", base="PluginEvents, object"),
        ],
    )
    def test_these_are_accepted(self, bundled, code):
        assert bundled(EVENTS, {"function.py": code}).type == "event"


class TestTheLibraryMixinsAreEventsClasses:
    """PluginScheduledSync and PluginAssets are built on @on, so they bring the events library in."""

    @pytest.mark.parametrize(
        "base, manifest, libraries",
        [
            ("PluginEvents", EVENTS, ["core", "events"]),
            ("PluginScheduledSync", f"{FN}include: [jobs]\n", ["core", "events", "jobs"]),
            ("PluginAssets", FN, ["core", "events", "assets"]),
        ],
    )
    def test_each_brings_what_it_needs_in_ahead_of_itself(self, bundled, base, manifest, libraries):
        files = {"function.py": listens("'chat.created'", base)}
        if base == "PluginAssets":
            files["assets/custom.css"] = "a{}\n"
        fn = bundled(manifest, files)
        assert fn.type == "event"
        code = without_guide(fn.content)
        for name in libraries:
            assert code.count(f"end plugin {name} library") == 1, name
        # It stands below the libraries that it is built on.
        ends = [code.index(f"end plugin {name} library") for name in libraries[:-1]]
        places = [*ends, code.index(f"class {base}")]
        assert places == sorted(places)

    def test_the_mixins_compose_and_each_handler_runs_once(self, tmp_path):
        namespace = running(
            tmp_path / "p",
            {
                "plugin.yaml": f"{FN}include: [jobs]\n",
                "assets/custom.css": "a{}\n",
                "function.py": (
                    "calls = []\n\n"
                    "class Event(PluginAssets, PluginScheduledSync):\n"
                    "    def __init__(self):\n"
                    "        super().__init__()\n"
                    "        self.valves = type('V', (), {'SYNC_INTERVAL_MINUTES': 0})()\n"
                    "    async def sync(self):\n        calls.append('sync')\n"
                    "    @on('chat.created')\n    def mine(self):\n        calls.append('mine')\n"
                ),
            },
        )
        namespace["plugin_every"] = lambda *a, **k: None
        namespace["plugin_stop_jobs"] = lambda: None
        asyncio.run(namespace["Event"]().event({}, "chat.created", "p"))
        asyncio.run(namespace["Event"]().event({}, "system.startup.completed", "p"))
        assert namespace["calls"] == ["mine", "sync"]


@pytest.mark.parametrize(
    "init, valves, extra",
    [
        ("", 3, None),
        (
            "    def __init__(self):\n        self.valves = type('V', (), {'N': 'mine'})\n",
            "mine",
            None,
        ),
        (
            "    def __init__(self):\n        super().__init__()\n"
            "        self.extra = self.valves.N + 1\n",
            3,
            4,
        ),
    ],
    ids=["no __init__", "one of its own", "one that calls super"],
)
def test_the_mixin_makes_the_valves(tmp_path, init, valves, extra):
    code = (
        "from pydantic import BaseModel\n\nclass Event(PluginEvents):\n"
        f"    class Valves(BaseModel):\n        N: int = 3\n\n{init}"
    )
    event = load(tmp_path, code)["Event"]()
    assert (event.valves.N, getattr(event, "extra", None)) == (valves, extra)

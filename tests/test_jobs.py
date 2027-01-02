"""The jobs library: claims, repeated jobs, work in the background, and the sync mixin with its
valves and its interval from plugin.yaml."""

from __future__ import annotations

import asyncio
import gc
import sys
import types

import pytest
from conftest import write_plugin

from owpp.bundle import bundle_function, load_function_files
from owpp.errors import OwppError
from owpp.layout import without_guide

HEX = "0" * 32


@pytest.fixture(autouse=True)
def _forget_jobs():
    """The library keeps its state in sys.modules, so that it survives a reload."""
    yield
    for name in [name for name in sys.modules if name.startswith("_plugin_")]:
        del sys.modules[name]


def load(
    tmp_path, code, manifest="function:\n  title: T\njobs: {}\n", name="demo", kind="function"
):
    """The names of a bundle, loaded as Open-WebUI loads a function or a tool."""
    folder = tmp_path / name
    write_plugin(folder, {"plugin.yaml": manifest, "function.py": code})
    module = types.ModuleType(f"{kind}_{name}_{HEX}")
    sys.modules[module.__name__] = module  # pydantic resolves annotations through it
    try:
        exec(compile(bundle_function(folder), f"{name}.py", "exec"), module.__dict__)
    finally:
        sys.modules.pop(module.__name__, None)
    return module.__dict__


SIMPLE = """
class Event(PluginScheduledSync):
    def __init__(self):
        self.valves = self.Valves()

    async def sync(self):
        pass
"""

OWN_VALVES = """
from pydantic import BaseModel, Field

class Event(PluginScheduledSync):
    class Valves(BaseModel):
        URL: str = Field(default="http://x", description="Where.")
        RETRIES: int = Field(default=3, description="How many.")

    def __init__(self):
        self.valves = self.Valves()

    async def sync(self):
        pass
"""


class TestTheLibrarySuppliesTheValves:
    def test_a_class_with_no_valves_of_its_own_gets_both(self, tmp_path):
        valves = load(tmp_path, SIMPLE)["Event"].Valves()
        assert list(valves.model_fields) == ["SYNC_INTERVAL_MINUTES"]
        assert valves.SYNC_INTERVAL_MINUTES == 60

    def test_they_are_added_after_the_functions_own(self, tmp_path):
        valves = load(tmp_path, OWN_VALVES)["Event"].Valves
        assert list(valves.model_fields) == ["URL", "RETRIES", "SYNC_INTERVAL_MINUTES"]
        assert valves().URL == "http://x"  # the function's own are untouched

    def test_they_have_descriptions_for_the_admin_ui(self, tmp_path):
        properties = load(tmp_path, SIMPLE)["Event"].Valves.model_json_schema()["properties"]
        assert "0 syncs only at startup" in properties["SYNC_INTERVAL_MINUTES"]["description"]

    def test_a_valve_the_function_defines_itself_wins(self, tmp_path):
        code = OWN_VALVES.replace(
            "        RETRIES: int",
            '        SYNC_INTERVAL_MINUTES: int = Field(default=5, description="Mine.")\n        RETRIES: int',
        )
        valves = load(tmp_path, code)["Event"].Valves
        assert valves().SYNC_INTERVAL_MINUTES == 5
        assert (
            valves.model_json_schema()["properties"]["SYNC_INTERVAL_MINUTES"]["description"]
            == "Mine."
        )

    def test_a_function_that_defines_the_valve_gets_its_own_class_back(self, tmp_path):
        code = OWN_VALVES.replace(
            "        RETRIES: int",
            "        SYNC_INTERVAL_MINUTES: int = Field(default=1)\n        RETRIES: int",
        )
        ns = load(tmp_path, code)
        assert list(ns["Event"].Valves.model_fields) == [
            "URL",
            "SYNC_INTERVAL_MINUTES",
            "RETRIES",
        ]
        assert ns["Event"].Valves().SYNC_INTERVAL_MINUTES == 1

    def test_a_subclass_of_a_sync_class_keeps_working(self, tmp_path):
        ns = load(tmp_path, SIMPLE + "\nclass Other(Event):\n    pass\n")
        assert ns["Other"].Valves().SYNC_INTERVAL_MINUTES == 60

    def test_it_works_beside_the_assets_mixin(self, tmp_path):
        folder = tmp_path / "p"
        write_plugin(
            folder,
            {
                "plugin.yaml": "function:\n  title: T\njobs: {sync_every_minutes: 9}\n",
                "assets/custom.css": "a{}\n",
                "function.py": SIMPLE.replace(
                    "PluginScheduledSync", "PluginAssets, PluginScheduledSync"
                ),
            },
        )
        module = types.ModuleType("function_p_" + HEX)
        sys.modules[module.__name__] = module
        try:
            exec(compile(bundle_function(folder), "p.py", "exec"), module.__dict__)
        finally:
            sys.modules.pop(module.__name__, None)
        assert module.Event.Valves().SYNC_INTERVAL_MINUTES == 9


class TestTheIntervalIsDeclaredInTheManifest:
    @pytest.mark.parametrize("minutes", [0, 1, 15, 1440])
    def test_it_is_the_valves_default(self, tmp_path, minutes):
        manifest = f"function:\n  title: T\njobs:\n  sync_every_minutes: {minutes}\n"
        assert minutes == load(tmp_path, SIMPLE, manifest)["Event"].Valves().SYNC_INTERVAL_MINUTES

    def test_the_key_brings_the_library_in_by_itself(self, tmp_path):
        folder = tmp_path / "p"
        write_plugin(
            folder,
            {
                "plugin.yaml": "function:\n  title: T\njobs: {sync_every_minutes: 5}\n",
                "function.py": SIMPLE,
            },
        )
        (fn,) = load_function_files(tmp_path)
        c = without_guide(fn.content)
        for end in (
            "end plugin core library",
            "end plugin events library",
            "end plugin jobs library",
        ):
            assert c.count(end) == 1, end

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ("-1", "0 or more"),
            ("soon", "whole number of minutes"),
            ("1.5", "whole number of minutes"),
            ("true", "whole number of minutes"),
            ("[5]", "whole number of minutes"),
        ],
    )
    def test_a_bad_interval_is_refused_when_bundling(self, tmp_path, value, message):
        folder = tmp_path / "p"
        write_plugin(
            folder,
            {
                "plugin.yaml": f"function:\n  title: T\njobs: {{sync_every_minutes: {value}}}\n",
                "function.py": SIMPLE,
            },
        )
        with pytest.raises(OwppError, match=message):
            load_function_files(tmp_path)

    def test_other_shapes_are_refused(self, tmp_path):
        for manifest, message in (
            ("function:\n  title: T\njobs: [5]\n", "must be a mapping"),
            ("function:\n  title: T\njobs: {every: 5}\n", "unknown key every"),
        ):
            folder = tmp_path / "x" / "p"
            write_plugin(folder, {"plugin.yaml": manifest, "function.py": SIMPLE})
            with pytest.raises(OwppError, match=message):
                load_function_files(tmp_path / "x")


class TestAdoptMarkers:
    def test_the_sync_owns_its_id_and_the_markers_it_adopts(self, tmp_path):
        manifest = (
            "function:\n  title: T\njobs:\n  adopt_markers: [old-sync, older-sync, old-sync]\n"
        )
        ns = load(tmp_path, SIMPLE, manifest)
        assert ns["plugin_sync_markers"]() == {"demo", "old-sync", "older-sync"}

    def test_without_the_key_it_owns_only_its_id(self, tmp_path):
        assert load(tmp_path, SIMPLE)["plugin_sync_markers"]() == {"demo"}

    def test_it_owns_nothing_when_it_cannot_tell_which_function_it_is(self, tmp_path):
        ns = load(tmp_path, SIMPLE, "function:\n  title: T\njobs:\n  adopt_markers: [old-sync]\n")
        ns["PLUGIN_FUNCTION_ID"] = None
        assert ns["plugin_sync_markers"]() == set()

    @pytest.mark.parametrize("value", ["old-sync", "[1]", '[""]', '[" old "]', "{a: b}"])
    def test_anything_but_a_list_of_markers_is_refused_when_bundling(self, tmp_path, value):
        folder = tmp_path / "p"
        manifest = f"function:\n  title: T\njobs:\n  adopt_markers: {value}\n"
        write_plugin(folder, {"plugin.yaml": manifest, "function.py": SIMPLE})
        with pytest.raises(OwppError, match="must be a list of markers"):
            load_function_files(tmp_path)


@pytest.mark.parametrize(("every_replica", "runs"), [(False, False), (True, True)])
def test_a_replica_without_the_claim_runs_only_an_every_replica_job(tmp_path, every_replica, runs):
    library = load(tmp_path, SIMPLE)
    ran = []

    async def another_replica_has_it(*args):
        return False

    async def active(*args):
        return True

    async def job():
        ran.append(True)

    async def main():
        library["plugin_every"]("t", 60, job, first_after=0, every_replica=every_replica)
        await asyncio.sleep(0.05)
        library["plugin_stop_jobs"]()

    library["plugin_claim"] = another_replica_has_it
    library["plugin_is_active"] = active
    asyncio.run(main())
    assert bool(ran) is runs


class FakeRedis:
    """The two commands that claims use."""

    def __init__(self):
        self.keys = {}

    async def set(self, key, value, nx, ex):
        if key in self.keys:
            return None
        self.keys[key] = ex
        return True

    async def delete(self, key):
        self.keys.pop(key, None)


@pytest.fixture(params=["in this process", "in Redis"])
def jobs(request, tmp_path):
    """Loads the library as a part of a plugin. All of them see one Redis, or none."""
    redis = FakeRedis() if request.param == "in Redis" else None
    app = types.SimpleNamespace(state=types.SimpleNamespace(redis=redis))

    def loaded(kind="function", name="demo"):
        names = load(tmp_path, SIMPLE, name=name, kind=kind)
        names["plugin_app"] = lambda: app
        return names

    return loaded


def test_a_claim_is_granted_once_and_can_be_given_back(jobs):
    names = jobs()

    async def main():
        assert await names["plugin_claim"]("k", 60)
        assert not await names["plugin_claim"]("k", 60)
        await names["plugin_unclaim"]("k")
        assert await names["plugin_claim"]("k", 60)

    asyncio.run(main())


class TestClaimed:
    def test_one_caller_has_the_claim_until_its_block_ends(self, jobs):
        claimed = jobs()["plugin_claimed"]

        async def main():
            async with claimed("k", 60) as first, claimed("k", 60) as second:
                assert (first, second) == (True, False)
            # The one without the claim did not end it for the other, and an error does.
            with pytest.raises(KeyError):
                async with claimed("k", 60) as mine:
                    assert mine
                    async with claimed("k", 60) as other:
                        assert not other
                    async with claimed("k", 60) as other:
                        assert not other
                    raise KeyError
            async with claimed("k", 60) as mine:
                assert mine

        asyncio.run(main())

    def test_with_wait_each_caller_gets_its_turn(self, jobs):
        claimed, log = jobs()["plugin_claimed"], []

        async def work(name):
            async with claimed("k", 60, wait=30) as mine:
                log.append((name, mine))
                await asyncio.sleep(0.01)
                log.append(name)

        async def main():
            await asyncio.gather(work("a"), work("b"))

        asyncio.run(main())
        assert log == [("a", True), "a", ("b", True), "b"]

    def test_it_gives_up_after_the_wait(self, jobs):
        claimed = jobs()["plugin_claimed"]

        async def main():
            async with claimed("k", 60), claimed("k", 60, wait=0.01) as mine:
                assert mine is False

        asyncio.run(main())

    def test_work_that_outlasts_its_claim_does_not_end_the_next_one(self, tmp_path):
        names, now = load(tmp_path, SIMPLE), [1000.0]
        names["_time"] = types.SimpleNamespace(time=lambda: now[0], monotonic=lambda: now[0])

        async def main():
            async with names["plugin_claimed"]("k", 5):
                now[0] += 6
                assert await names["plugin_claim"]("k", 5)
            assert not await names["plugin_claim"]("k", 5)

        asyncio.run(main())

    def test_a_plugins_function_and_tool_share_claims_and_other_plugins_do_not(self, jobs):
        function, tool, other = jobs(), jobs("tool"), jobs("tool", "other")

        async def main():
            assert await function["plugin_claim"]("k", 60)
            assert not await tool["plugin_claim"]("k", 60)
            assert await other["plugin_claim"]("k", 60)

        asyncio.run(main())


SYNC = """
class Event(PluginScheduledSync):
    def __init__(self, minutes=0):
        self.valves = self.Valves(SYNC_INTERVAL_MINUTES=minutes)
        self.calls = 0

    async def sync(self):
        self.calls += 1
"""


class TestTheSyncRuns:
    def test_on_startup_and_when_this_function_is_enabled_or_its_valves_are_saved(self, tmp_path):
        names, scheduled = load(tmp_path, SYNC), []
        names["plugin_every"] = lambda name, seconds, *a, **kw: scheduled.append((name, seconds))
        names["plugin_stop_jobs"] = lambda: scheduled.append("stopped")

        for name, event, runs in (
            ("system.startup.completed", {}, True),
            ("function.enabling", {"subject": {"id": "me"}}, True),
            ("function.valves_updated", {}, True),  # no subject: all functions
            ("function.valves_updated", {"subject": {"id": "other"}}, False),
            ("function.enabling", {"subject": {"id": "other"}}, False),
            ("chat.created", {}, False),
        ):
            for minutes, schedule in ((60, ("sync", 3600)), (0, "stopped")):
                scheduled.clear()
                plugin = names["Event"](minutes)
                asyncio.run(plugin.event(event, name, "me"))
                assert plugin.calls == int(runs), (name, event)
                assert scheduled == ([schedule] if runs else []), (name, event)

    def test_for_an_owner_that_a_subclass_can_change(self, tmp_path):
        names = load(
            tmp_path,
            SYNC + "\nclass Other(Event):\n    @property\n    def owner(self):\n"
            '        return "mine"\n',
        )
        assert names["Event"]().owner == "demo"
        assert names["Other"]().owner == "mine"


class TestEvery:
    @pytest.fixture
    def names(self, tmp_path, stand_ins):
        """The library in a function that `names["active"]` turns on and off."""

        class Functions:
            @staticmethod
            async def get_function_by_id(id):
                return types.SimpleNamespace(is_active=names["active"])

        stand_ins({"open_webui.models.functions": {"Functions": Functions}})
        names = load(tmp_path, SIMPLE)
        names["active"] = True
        return names

    def test_it_repeats_replaces_an_earlier_loop_and_stops_when_disabled(self, names):
        every, runs = names["plugin_every"], []

        async def job():
            runs.append(1)

        async def main():
            # claim ttl is 90% of the period, so use a period the sleep outlasts
            every("tick", 1.2, job, first_after=0.01)
            await asyncio.sleep(0.05)
            assert len(runs) == 1
            replaced = every("tick", 1.2, job, first_after=10)
            await asyncio.sleep(0.05)
            assert len(names["_jobs_state"]().loops) == 1  # not doubled
            replaced.cancel()
            names["_jobs_claims"]().clear()
            names["active"] = False
            task = every("tick", 0.05, job, first_after=0.01)
            await asyncio.wait_for(task, 1)  # ends by itself: the function is disabled

        asyncio.run(main())
        assert len(runs) == 1

    def test_a_failing_job_does_not_stop_the_loop(self, names):
        runs = []

        async def job():
            runs.append(1)
            raise RuntimeError("boom")

        async def always(key, ttl):  # the real claim lasts at least a second
            return True

        async def main():
            names["plugin_claim"] = always
            names["plugin_every"]("tick", 0.05, job, first_after=0.01)
            await asyncio.sleep(0.25)
            names["plugin_stop_jobs"]()

        asyncio.run(main())
        assert len(runs) >= 2


def test_stored_valves_are_read_fresh_and_unknown_keys_ignored(tmp_path, stand_ins):
    stored = {"A": 2, "junk": 1}

    class Functions:
        @staticmethod
        async def get_function_valves_by_id(id):
            return stored

    class Valves:
        def __init__(self, A=1, **ignored):
            self.A = A

    stand_ins({"open_webui.models.functions": {"Functions": Functions}})
    read = load(tmp_path, SIMPLE)["plugin_stored_valves"]
    assert asyncio.run(read(Valves)).A == 2
    stored.clear()
    assert asyncio.run(read(Valves)).A == 1


class TestSpawn:
    def test_one_job_runs_at_a_time_and_the_skipped_one_is_reported(self, tmp_path):
        spawn, log = load(tmp_path, SIMPLE)["plugin_spawn"], []

        async def main():
            gate = asyncio.Event()

            async def slow():
                log.append("slow start")
                await gate.wait()
                log.append("slow end")

            async def other():
                log.append("other")

            first = spawn("a", slow)
            await asyncio.sleep(0.01)
            await spawn("b", other, on_skip=lambda: log.append("skipped"))
            gate.set()
            await first

        asyncio.run(main())
        assert log == ["slow start", "skipped", "slow end"]


class TestInTheBackground:
    def test_many_run_at_the_same_time_and_outlive_a_reload(self, tmp_path):
        names, done = load(tmp_path, SIMPLE), []

        async def main():
            gate = asyncio.Event()

            async def job(name):
                await gate.wait()
                done.append(name)

            for name in ("a", "b"):
                names["plugin_background"](job(name))
            await asyncio.sleep(0)
            names.clear()  # Open-WebUI replaces the module, and nobody else holds the runs
            again = load(tmp_path, SIMPLE)
            gc.collect()
            runs = set(again["_jobs_state"]().tasks)
            assert len(runs) == 2
            gate.set()
            await asyncio.wait(runs)
            await asyncio.sleep(0)
            assert not again["_jobs_state"]().tasks

        asyncio.run(main())
        assert sorted(done) == ["a", "b"]

    def test_it_returns_the_task_and_logs_a_failure(self, tmp_path, caplog):
        names = load(tmp_path, SIMPLE)

        async def answer():
            return 42

        async def breaks():
            raise RuntimeError("boom")

        async def main():
            assert await names["plugin_background"](answer()) == 42
            stopped = names["plugin_background"](asyncio.sleep(60))
            failed = names["plugin_background"](breaks())
            stopped.cancel()
            await asyncio.wait([stopped, failed])
            await asyncio.sleep(0)

        asyncio.run(main())
        (record,) = caplog.records  # a job that was stopped is no failure
        assert "breaks" in record.getMessage() and "boom" in str(record.exc_info[1])

"""The jobs library: claims, work in the background, and the sync mixin with its valves and its
interval from plugin.yaml."""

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

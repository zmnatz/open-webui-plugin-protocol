"""The sync mixin supplies its own valves, and the default interval is declared in plugin.yaml."""

from __future__ import annotations

import asyncio
import sys
import types

import pytest
from conftest import write_plugin

from owpp.bundle import bundle_function, load_function_files
from owpp.errors import OwppError
from owpp.layout import without_guide

HEX = "0" * 32


def load(tmp_path, code, manifest="function:\n  title: T\njobs: {}\n", name="demo"):
    folder = tmp_path / name
    write_plugin(folder, {"plugin.yaml": manifest, "function.py": code})
    module = types.ModuleType(f"function_{name}_{HEX}")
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

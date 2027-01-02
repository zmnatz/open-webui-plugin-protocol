"""The Shared Assets Protocol end to end: bundled plugins publish their assets/ files and the
real shared route (the vendored block) serves them, through Starlette."""

from __future__ import annotations

import asyncio

import pytest
from conftest import FN, running
from starlette.applications import Starlette
from starlette.testclient import TestClient

LOADER = "/static/loader.js"
CSS = "/static/custom.css"


def load(tmp_path, files, manifest=FN, plugin_id="theme"):
    """Bundle a plugin folder and run it as Open-WebUI would: a module named function_<id>_<hex>."""
    return running(tmp_path / plugin_id, {"plugin.yaml": manifest, **files})


def send(namespace, app, name, subject=None):
    """Deliver one lifecycle event to the plugin's Event, as Open-WebUI does."""
    event = {"subject": {"id": subject}} if subject else {}
    asyncio.run(namespace["Event"]().event(event, __event_name__=name, __app__=app))


def started(namespace, app):
    send(namespace, app, "system.startup.completed")


@pytest.fixture
def app():
    return Starlette()


def get(app, path, **headers):
    return TestClient(app).get(path, headers=headers)


class TestPublishing:
    def test_both_files_are_served_with_the_plugins_markers(self, tmp_path, app):
        ns = load(
            tmp_path,
            {"assets/loader.js": "boot();\n", "assets/custom.css": "a{color:red}\n"},
        )
        started(ns, app)
        js, css = get(app, LOADER), get(app, CSS)
        assert js.status_code == css.status_code == 200
        assert js.headers["content-type"].startswith("application/javascript")
        assert css.headers["content-type"].startswith("text/css")
        assert js.text.startswith("// owui:theme:start\n") and js.text.rstrip().endswith(
            "// owui:theme:end"
        )
        assert css.text.startswith("/* owui:theme:start */\na{color:red}\n/* owui:theme:end */")

    def test_the_script_runs_in_its_own_function_in_strict_mode_with_a_try_catch(
        self, tmp_path, app
    ):
        """`return` works at the top of the file, and a top-level const cannot clash with another
        plugin's in the shared loader.js, because both are inside this function."""
        script = "if (window.__x) return;\nconst shared = 1;\n"
        started(load(tmp_path, {"assets/loader.js": script}), app)
        text = get(app, LOADER).text
        assert f'(function () {{\n  "use strict";\n  try {{\n{script}  }} catch (e) {{' in text
        assert 'console.error("[theme]", e);' in text
        assert text.count("(function () {") == 1 and text.count('"use strict"') == 1

    def test_wrap_false_leaves_the_script_as_written(self, tmp_path, app):
        ns = load(
            tmp_path,
            {"assets/loader.js": "boot();\n"},
            FN + "assets: {wrap: false}\n",
        )
        started(ns, app)
        assert "try {" not in get(app, LOADER).text

    def test_a_plugin_with_only_a_stylesheet(self, tmp_path, app):
        """Nothing is published until the function loads. The stylesheet is never wrapped, and
        the other path is left alone. The browser's cache validator works."""
        ns = load(tmp_path, {"assets/custom.css": "a{}\n"})
        assert get(app, CSS).status_code == 404
        started(ns, app)
        css = get(app, CSS)
        assert css.status_code == 200 and "function" not in css.text
        assert get(app, LOADER).status_code == 404
        assert get(app, CSS, **{"If-None-Match": css.headers["etag"]}).status_code == 304


class TestSharingWithOtherPlugins:
    def test_two_plugins_share_the_files_ordered_by_order(self, tmp_path, app):
        for name, order in (("late", 10), ("early", -10)):  # loaded second, but composed first
            manifest = f"{FN}assets: {{order: {order}}}\n"
            files = {"assets/custom.css": f".{name}{{}}\n", "assets/loader.js": f"{name}();\n"}
            started(load(tmp_path, files, manifest, name), app)
        text = get(app, CSS).text
        assert text.index(".early{}") < text.index(".late{}")
        assert "owui:early:start" in text and "owui:late:start" in text
        text = get(app, LOADER).text
        assert "early();" in text and "late();" in text

    def test_a_deleted_plugin_is_withdrawn_by_the_next_event_of_another(self, tmp_path, app):
        gone = load(tmp_path, {"assets/custom.css": ".gone{}\n"}, plugin_id="gone")
        stays = load(tmp_path, {"assets/custom.css": ".stays{}\n"}, plugin_id="stays")
        started(gone, app)
        started(stays, app)
        assert ".gone{}" in get(app, CSS).text
        send(
            stays, app, "function.deleted", subject="gone"
        )  # a deleted plugin never sees its own deletion
        text = get(app, CSS).text
        assert ".gone{}" not in text and ".stays{}" in text


class TestSwitchingOffAndOn:
    def test_disabling_the_function_withdraws_its_fragments(self, tmp_path, app):
        ns = load(tmp_path, {"assets/custom.css": "a{}\n"})
        started(ns, app)
        send(ns, app, "function.disabling", subject="someone_else")
        assert "a{}" in get(app, CSS).text
        send(ns, app, "function.disabling", subject="theme")
        assert get(app, CSS).text == ""  # the protocol's way to switch a fragment off
        send(ns, app, "function.enabling", subject="theme")
        assert "a{}" in get(app, CSS).text


class TestVariables:
    """asset_vars() fills __NAME__ placeholders, so a valve can reach the script and the stylesheet."""

    FUNCTION = (
        "class Event(PluginAssets):\n"
        "    accent = '#4f46e5'\n"
        "    def asset_vars(self):\n"
        "        return {'ACCENT': Event.accent}\n"
    )

    def build(self, tmp_path):
        return load(
            tmp_path,
            {
                "function.py": self.FUNCTION,
                "assets/custom.css": ":root { --accent: __ACCENT__; --other: __UNKNOWN__; }\n",
                "assets/loader.js": "var accent = '__ACCENT__';\n",
            },
        )

    def test_placeholders_are_filled_and_unknown_ones_are_left(self, tmp_path, app):
        started(self.build(tmp_path), app)
        css = get(app, CSS).text
        assert "--accent: #4f46e5;" in css and "--other: __UNKNOWN__;" in css
        assert "var accent = '#4f46e5';" in get(app, LOADER).text

    def test_a_value_is_served_as_written_even_when_it_holds_a_placeholder(self, tmp_path, app):
        """Every placeholder is filled in one pass: a value (often a valve someone typed) that
        holds another placeholder's text is not filled again, whatever order the names sort in,
        and a placeholder used twice is filled both times (#69)."""
        ns = load(
            tmp_path,
            {
                "function.py": (
                    "class Event(PluginAssets):\n"
                    "    def asset_vars(self):\n"
                    "        return {'NOTE': 'see __ROUTE__ or __A__', 'ROUTE': '/r', 'A': 'x __NOTE__'}\n"
                ),
                "assets/loader.js": "log('__NOTE__', '__ROUTE__', '__A__', '__ROUTE__');\n",
            },
        )
        started(ns, app)
        assert "log('see __ROUTE__ or __A__', '/r', 'x __NOTE__', '/r');" in get(app, LOADER).text

    def test_the_fragment_is_only_rebuilt_when_the_values_change(self, tmp_path, app):
        ns = self.build(tmp_path)
        started(ns, app)
        assert "#4f46e5" in get(app, CSS).text
        state = ns["_asset_state"]["cache"]["custom.css"]
        get(app, CSS)
        assert ns["_asset_state"]["cache"]["custom.css"] is state  # the same prebuilt string
        ns["Event"].accent = "#ff0000"
        assert "--accent: #ff0000;" in get(app, CSS).text


class TestWithLiveReload:
    """include: [live_reload] gates the fragments on the add-on's own active flag."""

    @pytest.fixture(autouse=True)
    def _stub_open_webui(self, stand_ins):
        codec = type("JSONCodec", (), {})
        stand_ins({"open_webui.utils.json_codec": {"JSONCodec": codec}})

    def build(self, tmp_path):
        return load(
            tmp_path,
            {"assets/custom.css": "a{}\n"},
            FN + "include: [live_reload]\n",
        )

    def test_it_publishes_once_loaded_and_withdraws_when_disabled(self, tmp_path, app):
        ns = self.build(tmp_path)
        assert "reload_active" in ns and "reload_bootstrap" in ns
        started(ns, app)
        assert "a{}" in get(app, CSS).text
        send(ns, app, "function.disabling", subject="theme")
        assert get(app, CSS).text == ""
        send(ns, app, "function.enabling", subject="theme")
        assert "a{}" in get(app, CSS).text

    def test_register_is_the_function_the_add_on_calls(self, tmp_path, app):
        ns = self.build(tmp_path)
        ns["register"](app)  # what reload_mark_loaded does on any container
        ns["reload_state"](app)["active"] = True
        assert "a{}" in get(app, CSS).text

"""The libraries that need no Open-WebUI: json_fetch, identity, managed, templates and config."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import library

HEX = "0123456789abcdef0123456789abcdef"

# ---- json_fetch -----------------------------------------------------------------------------

fetch_json = library("plugin_json_fetch").plugin_fetch_json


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


def test_it_returns_json_and_sends_a_bearer_only_when_given():
    with JsonServer({"ok": True}) as server:
        assert asyncio.run(fetch_json(server.url)) == {"ok": True}
        assert server.seen == [None]
        asyncio.run(fetch_json(server.url, key="secret"))
        assert server.seen == [None, "Bearer secret"]


def test_a_non_ok_answer_is_logged_with_its_status_and_raises(caplog):
    with (
        JsonServer({"detail": "bad key"}, status=401) as server,
        pytest.raises(RuntimeError, match="HTTP 401"),
    ):
        asyncio.run(fetch_json(server.url, key="wrong"))
    assert ["HTTP 401" in r.getMessage() for r in caplog.records if r.levelname == "ERROR"] == [
        True
    ]


def test_the_timeout_applies():
    with (
        JsonServer({"ok": True}, delay=0.2) as server,
        pytest.raises((asyncio.TimeoutError, TimeoutError)),
    ):
        asyncio.run(fetch_json(server.url, timeout=0.05))


# ---- identity -------------------------------------------------------------------------------


@pytest.fixture
def identified(stand_ins):
    """Loads a library below the identity library, in a module with this name."""
    stand_ins({"open_webui.utils.json_codec": {"JSONCodec": object}})
    return lambda name, module: library("plugin_identity", name, module=module)


def test_a_function_and_a_tool_know_their_id_and_kind(identified):
    for name, kind, id in (
        ("function_demo_" + HEX, "function", "demo"),
        ("tool_demo_" + HEX, "tool", "demo"),
        ("function_old_style", "function", "old_style"),
    ):
        lib = identified("shared_assets", name)
        assert (kind, id) == (lib.PLUGIN_KIND, lib.PLUGIN_ID)
        assert (id if kind == "function" else None) == lib.PLUGIN_FUNCTION_ID
        assert (id if kind == "tool" else None) == lib.PLUGIN_TOOL_ID
        # The vendored protocol's key is the kind and id, joined as it writes them.
        assert f"{kind}_{id}" == lib.ASSET_KEY
        if kind == "function":
            live = identified("live_reload", name)
            assert live.RELOAD_FUNCTION_ID == lib.PLUGIN_FUNCTION_ID


def test_outside_open_webui_the_identity_is_unknown(identified):
    lib = identified("shared_assets", "somewhere_else")
    assert lib.PLUGIN_KIND is lib.PLUGIN_ID is lib.PLUGIN_FUNCTION_ID is lib.PLUGIN_TOOL_ID is None
    assert lib.ASSET_KEY == "somewhere_else"  # noqa: SIM300


# ---- managed --------------------------------------------------------------------------------

managed_plan = library("plugin_managed").managed_plan


def test_no_owned_id_is_a_no_op():
    plan = managed_plan(["a", "b"], ["a", "c"], set())
    assert plan.keep == ("a", "b")
    assert (plan.add, plan.replace, plan.remove, plan.blocked) == ((), (), (), ())


def test_it_keeps_adds_replaces_and_removes_by_ownership():
    plan = managed_plan(["a", "b", "manual"], ["a", "c"], {"a", "b"}, prune=True)
    assert plan.keep == ("manual",)
    assert plan.add == ("c",)
    assert plan.replace == ("a",)
    assert plan.remove == ("b",)
    assert plan.blocked == ()


def test_without_pruning_an_owned_entry_that_is_gone_keeps():
    plan = managed_plan(["a", "b"], ["a"], {"a", "b"}, prune=False)
    assert (plan.keep, plan.replace, plan.remove) == (("b",), ("a",), ())


def test_an_entry_not_ours_blocks_a_collision_unless_taken_over():
    kept = managed_plan(["a", "manual"], ["a", "manual", "new"], {"a"})
    assert kept.keep == ("manual",)
    assert kept.blocked == ("manual",)
    assert kept.replace == ("a",)
    assert kept.add == ("new",)

    adopted = managed_plan(["a", "manual"], ["a", "manual", "new"], {"a"}, take_over=True)
    assert adopted.keep == ()
    assert adopted.blocked == ()
    assert adopted.replace == ("a", "manual")
    assert adopted.add == ("new",)


# ---- templates ------------------------------------------------------------------------------


@pytest.fixture
def templates():
    files = {
        "page.html": {"content": "<p>__TOKEN__</p>\n"},
        "img/b.bin": {"content": "/wA=", "encoding": "base64"},
    }
    return library("plugin_templates", TEMPLATES=files)


def test_text_for_a_template_and_bytes_for_a_binary_one(templates):
    assert templates.plugin_template_text("page.html") == "<p>__TOKEN__</p>\n"
    assert templates.plugin_template_bytes("img/b.bin") == b"\xff\x00"
    assert templates.plugin_template_files() == ["img/b.bin", "page.html"]


def test_a_missing_file_is_an_error(templates):
    with pytest.raises(FileNotFoundError):
        templates.plugin_template_text("nope.html")


def test_nothing_is_served(templates):
    assert not hasattr(templates, "plugin_mount")
    assert not hasattr(templates, "plugin_static_serve")


# ---- config ---------------------------------------------------------------------------------


def config(data):
    """The library with `data` as the plugin's config.yaml. It takes plugin_env from core."""
    return library("plugin_core", "plugin_config", CONFIG=data)


def test_mappings_merge_and_everything_else_is_replaced():
    module = config({"a": {"x": 1}, "list": [3], "n": 2})
    merged = module.plugin_config({"a": {"y": 2}, "list": [1, 2], "n": 1, "kept": True})
    assert merged == {"a": {"y": 2, "x": 1}, "list": [3], "n": 2, "kept": True}


def test_a_scalar_over_a_mapping_and_the_reverse_replace():
    module = config({"a": 5, "b": {"x": 1}})
    assert module.plugin_config({"a": {"y": 2}, "b": 7}) == {"a": 5, "b": {"x": 1}}


def test_neither_the_defaults_nor_the_embedded_data_are_shared_with_callers():
    module = config({"a": {"x": [1]}})
    defaults = {"d": {"k": 1}}
    first = module.plugin_config(defaults)
    first["a"]["x"].append(2)
    first["d"]["k"] = 9
    assert defaults == {"d": {"k": 1}}
    assert module.plugin_config(defaults) == {"a": {"x": [1]}, "d": {"k": 1}}


def test_no_defaults_is_just_the_file():
    assert config({"a": 1}).plugin_config() == {"a": 1}

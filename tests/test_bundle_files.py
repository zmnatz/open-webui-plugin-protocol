"""The files that a bundle carries as data: static/, templates/, assets/ and config.yaml."""

from __future__ import annotations

import json
import re

import pytest
from conftest import EVENT, FN, TOOLS, tool_code

from owpp.bundle import load_function_files
from owpp.errors import OwppError
from owpp.layout import without_guide

FILTER_CLASS = {"function.py": "class Filter:\n    pass\n"}


def _data(fn, name):
    """What the bundle has as the data of a library."""
    line = re.search(rf'^_{name} = _json\.loads\((".*")\)$', fn.content, re.M)
    assert line, f"no {name} data in the bundle"
    return json.loads(json.loads(line[1]))


@pytest.mark.parametrize("folder", ["static", "templates", "assets"])
def test_an_empty_folder_is_refused(functions_dir, folder):
    plugins = functions_dir({"viz/plugin.yaml": FN, "viz/function.py": EVENT})
    (plugins / "viz" / folder).mkdir()
    error = "neither loader.js nor custom.css" if folder == "assets" else f"{folder}/ has no files"
    with pytest.raises(OwppError, match=error):
        load_function_files(plugins)


class TestStatic:
    """Files that are served as they are."""

    def test_a_static_folder_brings_in_routes_and_static_and_embeds_its_files(self, bundled):
        fn = bundled(
            FN + "static:\n  prefix: /demo\n",
            {
                **FILTER_CLASS,
                "static/app.js": "console.log(1)\n",
                "static/img/a.bin": "x",
                "static/img/b.bin": bytes([0xFF, 0x00]),
            },
        )
        c = fn.content
        assert c.index("def plugin_mount(") < c.index("def plugin_static_serve(")
        assert c.index("plugin_static_ensure()\n") < c.index("class Filter:")
        data = _data(fn, "STATIC")
        assert (data["prefix"], data["access"]) == ("/demo", "user")
        assert sorted(data["files"]) == ["app.js", "img/a.bin", "img/b.bin"]
        assert data["files"]["img/b.bin"]["encoding"] == "base64"
        assert "plugin_template_text" not in c  # no templates folder, no templates library

    @pytest.mark.parametrize("access", ["user", "admin", "public"])
    def test_the_access_is_embedded_and_the_prefix_is_the_plugins_id(self, bundled, access):
        files = {**FILTER_CLASS, "static/a.txt": "a"}
        data = _data(bundled(f"{FN}static: {{access: {access}}}\n", files), "STATIC")
        assert (data["access"], data["prefix"]) == (access, "/viz")

    @pytest.mark.parametrize(
        ("section", "file", "error"),
        [
            ("static: {prefix: /a b}\n", "static/a.txt", "prefix must be a path"),
            # The older layout is refused, not silently left out.
            ("", "public/a.txt", r"public/ is now two folders: static/.*templates/"),
            (
                "static: {dynamic: [a.txt]}\n",
                "static/a.txt",
                r"unknown key dynamic \(known: prefix, access\)",
            ),
            ("static: {}\n", "page.html", r"static: needs a static/ folder"),
        ],
    )
    def test_what_cannot_be_served_is_refused(self, bundled, section, file, error):
        with pytest.raises(OwppError, match=error):
            bundled(FN + section, {**FILTER_CLASS, file: "a"})


class TestTemplates:
    """Files that the function renders, never served."""

    TOOL_READS = {
        **FILTER_CLASS,
        "tool.py": (
            "from owpp.lib import plugin_template_files\n\n"
            "FILES = plugin_template_files()\n\nclass Tools:\n    pass\n"
        ),
        "templates/page.html": "<p>the function's page</p>\n",
        "templates/card/card.html": "<p>card</p>\n",
        "templates/card/card.css": "p {}\n",
        "templates/embed.html": "<p>embed</p>\n",
    }
    TOOL = FN + "tool:\n  id: t\n  include: [templates]\n"

    def test_a_templates_folder_is_embedded_and_never_served(self, bundled):
        fn = bundled(
            FN,
            {
                **FILTER_CLASS,
                "templates/page.html": "<p>__TOKEN__</p>\n",
                "templates/img/b.bin": bytes([0xFF, 0x00]),
            },
        )
        c = fn.content
        assert c.index("def plugin_template_text(") < c.index("class Filter:")
        data = _data(fn, "TEMPLATES")
        assert (
            data["page.html"]["content"] == "<p>__TOKEN__</p>\n"
            and data["img/b.bin"]["encoding"] == "base64"
        )
        for served in ("def plugin_mount(", "def plugin_static_serve(", "end plugin core library"):
            assert served not in c, (
                served
            )  # nothing is mounted: no routes, no static, not even core
        assert "end plugin identity library" in c  # every bundle knows its id
        assert "end plugin managed library" in c  # and its ownership decision

    def test_a_template_can_be_read_back_by_the_bundled_function(self, bundled):
        ns: dict = {}
        exec(
            compile(
                bundled(
                    FN,
                    {
                        "function.py": (
                            "from owpp.lib import plugin_template_text\n\n"
                            'class Event:\n    pass\n\nPAGE = plugin_template_text("page.html")\n'
                        ),
                        "templates/page.html": 'a "quoted" \\ page\n',
                    },
                ).content,
                "bundle.py",
                "exec",
            ),
            ns,
        )
        assert ns["PAGE"] == 'a "quoted" \\ page\n' and ns["plugin_template_files"]() == [
            "page.html"
        ]

    @pytest.mark.parametrize(
        ("listed", "files"),
        [
            ("", ["card/card.css", "card/card.html", "embed.html", "page.html"]),
            (
                "  templates: [card/, embed.html]\n",
                ["card/card.css", "card/card.html", "embed.html"],
            ),
        ],
        ids=["all of them", "those that it lists"],
    )
    def test_a_tool_that_includes_templates_reads(self, bundled, listed, files):
        """tool.py has no other way to keep a page out of a Python string, now that {{file:NAME}} is
        deprecated. `tool: templates:` names the files, or the folders, so that a function's large
        page is not copied into its tool."""
        fn = bundled(self.TOOL + listed, self.TOOL_READS)
        tool = tool_code(fn)
        ns: dict = {"__name__": "tool_t_" + "0" * 32}
        exec(compile(tool, "tool.py", "exec"), ns)
        assert ns["FILES"] == files
        assert ns["plugin_template_text"]("embed.html") == "<p>embed</p>\n"
        assert ("the function's page" in tool) is ("page.html" in files)
        assert "templates:" not in tool.split('"""')[1]  # not in the tool's header
        assert "the function's page" in fn.content  # the function still has every file

    def test_a_tool_that_does_not_ask_has_no_templates(self, bundled):
        fn = bundled(FN + "tool:\n  id: t\n", {**self.TOOL_READS, "tool.py": TOOLS})
        assert "embed</p>" not in tool_code(fn) and "embed</p>" in fn.content

    @pytest.mark.parametrize(
        ("listed", "error"),
        [
            ("[cards/]", r"tool\.templates: `cards/` is not in templates/"),
            (
                "[card]",
                r"tool\.templates: `card` is not in templates/ \(a folder is written `card/`\)",
            ),
            ("card/", r"tool\.templates must be a list of paths in templates/"),
            ("['']", r"tool\.templates must be a list of paths in templates/"),
        ],
    )
    def test_a_list_that_names_nothing_is_refused(self, bundled, listed, error):
        with pytest.raises(OwppError, match=error):
            bundled(f"{self.TOOL}  templates: {listed}\n", self.TOOL_READS)

    def test_a_list_needs_the_tool_to_include_templates(self, bundled):
        with pytest.raises(OwppError, match=r"tool\.templates needs `templates` in tool\.include"):
            bundled(
                FN + "tool:\n  id: t\n  templates: [embed.html]\n",
                {**self.TOOL_READS, "tool.py": TOOLS},
            )

    def test_static_and_templates_can_be_in_one_plugin(self, bundled):
        c = bundled(FN, {**FILTER_CLASS, "static/a.txt": "a", "templates/p.html": "p"}).content
        assert "end plugin static library" in c and "end plugin templates library" in c


class TestAssets:
    """assets/loader.js and assets/custom.css: fragments of the Shared Assets Protocol."""

    # In a Python string this loader would end the string early.
    LOADER = 'console.log("hi from the plugin");\nvar q = """still fine""";\n'
    CSS = ":root { --x: __ACCENT__; }\n"
    FILES = {"assets/loader.js": LOADER, "assets/custom.css": CSS}

    def test_a_plugin_with_only_assets_gets_a_generated_event(self, bundled):
        fn = bundled(FN, self.FILES)
        assert fn.type == "event"
        assert "(owpp_declared, PluginAssets)" in fn.content
        assert fn.content.endswith("\n")
        assert _data(fn, "ASSETS") == {
            "id": "viz",
            "order": 0,
            "wrap": True,
            "files": {"loader.js": self.LOADER, "custom.css": self.CSS},
        }

    def test_the_protocol_blocks_come_in_by_themselves_in_the_right_order(self, bundled):
        c = without_guide(bundled(FN, self.FILES).content)
        for end in (
            "end shared asset block",
            "end plugin core library",
            "end plugin assets library",
        ):
            assert c.count(end) == 1, end
        assert (
            c.index("end shared asset block")
            < c.index("end plugin core library")
            < c.index("def plugin_assets_register(")
            < c.index("\nclass Event:")
        )
        assert "end live reload block" not in c  # live reload is opt-in

    def test_live_reload_is_opt_in_and_needs_nothing_else_listed(self, bundled):
        c = bundled(FN + "include: [live_reload]\n", self.FILES).content
        assert (
            c.index("end live reload block")
            < c.index("end shared asset block")
            < c.index("class Event(PluginAssets)")
        )

    def test_settings_order_and_wrap(self, bundled):
        data = _data(bundled(FN + "assets:\n  order: -5\n  wrap: false\n", self.FILES), "ASSETS")
        assert (data["order"], data["wrap"]) == (-5, False)

    def test_one_of_the_two_files_is_enough(self, bundled):
        fn = bundled(FN, {"assets/custom.css": "a{}\n"})
        assert list(_data(fn, "ASSETS")["files"]) == ["custom.css"]

    @pytest.mark.parametrize(
        ("section", "files", "error"),
        [
            ("assets: {order: late}\n", FILES, r"assets\.order must be a whole number"),
            ("assets: {order: true}\n", FILES, r"assets\.order must be a whole number"),
            ("assets: {wrap: sure}\n", FILES, r"assets\.wrap must be true or false"),
            ("assets: {colour: red}\n", FILES, r"unknown key colour"),
            ("assets: [a]\n", FILES, r"must be a mapping"),
            ("assets: {order: 1}\n", {"function.py": EVENT}, "needs an assets/ folder"),
            ("", FILES | {"assets/logo.png": b"\x89PNG"}, "only loader.js and custom.css"),
            ("", FILES | {"function.py": EVENT}, r"class Event\(PluginAssets\)"),
            ("tool: {id: t, title: T}\n", FILES | {"tool.py": TOOLS}, "needs a function.py"),
        ],
    )
    def test_what_cannot_work_is_refused(self, bundled, section, files, error):
        with pytest.raises(OwppError, match=error):
            bundled(FN + section, files)

    def test_a_function_py_with_the_mixin_is_bundled_after_the_libraries(self, bundled):
        code = (
            "from owpp.lib import PluginAssets\n\n"
            "class Event(PluginAssets):\n    def asset_vars(self):\n        return {}\n"
        )
        c = bundled(FN, self.FILES | {"function.py": code}).content
        assert c.index("class PluginAssets(PluginEvents):") < c.index("\nclass Event:")


class TestConfig:
    """config.yaml: parsed when bundling, embedded as data, read with plugin_config()."""

    def test_it_is_embedded_before_the_code_and_laid_over_the_defaults(self, bundled):
        fn = bundled(
            FN,
            {
                "function.py": EVENT,
                "config.yaml": "retries: 3\nservers:\n  a: {name: A}\ntags: [x]\n",
            },
        )
        assert without_guide(fn.content).count("end plugin config library") == 1
        assert fn.content.index("def plugin_config(") < fn.content.index("class Event:")
        assert _data(fn, "CONFIG") == {"retries": 3, "servers": {"a": {"name": "A"}}, "tags": ["x"]}
        ns: dict = {}
        exec(compile(fn.content, "bundle.py", "exec"), ns)
        assert ns["plugin_config"]({"retries": 1, "timeout": 15, "servers": {"b": {}}}) == {
            "retries": 3,
            "timeout": 15,
            "servers": {"b": {}, "a": {"name": "A"}},
            "tags": ["x"],
        }

    @pytest.mark.parametrize(
        ("text", "data"),
        [
            (
                "mode: on\nanswer: no\nclock: 12:30\nreal: true\nn: 007\n",
                {"mode": "on", "answer": "no", "clock": "12:30", "real": True, "n": 7},
            ),
            ("", {}),
        ],
        ids=["YAML 1.2, so on and no stay text", "an empty file"],
    )
    def test_it_is_read_as(self, bundled, text, data):
        fn = bundled(FN, {"function.py": EVENT, "config.yaml": text})
        assert _data(fn, "CONFIG") == data

    @pytest.mark.parametrize(
        ("text", "error"),
        [
            ("servers: [a\n", r"config\.yaml: not valid YAML"),
            ("- a\n- b\n", "must be a mapping"),
        ],
    )
    def test_a_mistake_in_it_fails_the_bundle_not_the_deployed_plugin(self, bundled, text, error):
        with pytest.raises(OwppError, match=error):
            bundled(FN, {"function.py": EVENT, "config.yaml": text})

    def test_the_tool_bundle_does_not_get_it(self, bundled):
        fn = bundled(
            FN + "tool:\n  id: t\n  title: T\n",
            {"function.py": EVENT, "tool.py": TOOLS, "config.yaml": "a: 1\n"},
        )
        assert "plugin_config" not in tool_code(fn)

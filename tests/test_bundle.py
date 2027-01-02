"""The bundler: headers and ids, function folders, function types, and the keys of plugin.yaml."""

from __future__ import annotations

import pytest
from conftest import EVENT, FILTER, FN, TOOLS, above_runtime, embedded, sketch

from owpp.bundle import (
    FUNCTION_TYPES,
    FunctionFile,
    check_frontmatter,
    function_type,
    load_function_files,
    parse_frontmatter,
)
from owpp.deploy import MANAGED_BY, Result, plan_deploy, render_report
from owpp.errors import OwppError
from owpp.layout import without_guide
from owpp.manifest import MANIFEST_KEYS
from owpp.openwebui import FunctionMeta
from owpp.protocol import VERSION
from owpp.unbundle import unbundle


class TestFrontmatterAndIds:
    def test_reads_the_one_line_header_values(self):
        meta = parse_frontmatter(FILTER)
        assert meta["title"] == "Demo Filter"
        assert meta["description"] == "A demo filter."

    def test_uses_the_lowercased_filename_stem_as_the_function_id(self, functions_dir):
        files = load_function_files(functions_dir({"one.py": FILTER, "Two_Fn.py": FILTER}))
        assert [f.id for f in files] == ["two_fn", "one"]
        assert files[0].name == "Demo Filter"

    def test_refuses_a_header_value_open_webui_cannot_read(self, functions_dir):
        folded = FILTER.replace(
            "description: A demo filter.", "description: >\n  A demo\n  filter."
        )
        with pytest.raises(OwppError, match="one `key: value` per line"):
            check_frontmatter("x.py", folded)
        literal = FILTER.replace("description: A demo filter.", "description: |\n  A demo")
        with pytest.raises(OwppError, match="one `key: value` per line"):
            check_frontmatter("x.py", literal)
        with pytest.raises(OwppError, match=r"x\.py"):
            load_function_files(functions_dir({"x.py": folded}))
        check_frontmatter("x.py", FILTER)  # no error

    def test_global_true_in_the_docstring_only(self, functions_dir):
        with_global = FILTER.replace("author: me\n", "author: me\nglobal: true\n")
        not_global = FILTER.replace("author: me\n", "author: me\nglobal: false\n")
        files = load_function_files(
            functions_dir({"a.py": with_global, "b.py": FILTER, "c.py": not_global})
        )
        assert [(f.id, f.want_global) for f in files] == [("a", True), ("b", False), ("c", False)]

    def test_flags_an_id_open_webui_would_reject(self):
        plan = plan_deploy([FunctionFile(id="bad-name", file="bad-name.py", content="x")], [])
        assert plan[0].action == "invalid"

    def test_treats_trailing_whitespace_and_crlf_as_unchanged(self):
        live = [
            {
                "id": "a",
                "content": "x = 1\r\n\n",
                "meta": {"description": "d", "managed_by": MANAGED_BY},
            }
        ]
        plan = plan_deploy(
            [
                FunctionFile(
                    id="a", file="a.py", content="x = 1\n", meta=FunctionMeta(MANAGED_BY, "d")
                )
            ],
            live,
        )
        assert plan[0].action == "unchanged"

    def test_reads_headers_line_by_line_like_open_webui(self):
        header = '"""\ntitle: A\nauthor: @G30\nglobal: true\nversion: 1.2.3\n"""\n'
        assert parse_frontmatter(header) == {
            "title": "A",
            "author": "@G30",
            "global": True,
            "version": "1.2.3",
        }

    @pytest.mark.parametrize(
        ("function", "tool", "header", "tool_header"),
        [
            # `version: 1.10` is not the number 1.1. `global:` is still true or false.
            (
                "title: 007\n  version: 1.10\n  flag: True\n  global: False",
                "title: 1e3, version: 2.00",
                "title: 007\nversion: 1.10\nflag: True\n",
                "title: 1e3\nversion: 2.00\n",
            ),
            # YAML 1.1 would turn `on` into True and 12:30 into 750.
            (
                "title: 'on'\n  version: 12:30\n  note: no",
                "title: no",
                "title: on\nversion: 12:30\nnote: no\n",
                "title: no\n",
            ),
        ],
    )
    def test_a_plugin_yaml_header_value_is_the_text_written(
        self, bundled, function, tool, header, tool_header
    ):
        fn = bundled(
            f"function:\n  {function}\ntool: {{id: t, {tool}}}\n",
            {"function.py": "class Filter:\n    pass\n", "tool.py": TOOLS},
        )
        assert fn.content.startswith(f'"""\n{header}')
        assert fn.want_global is False
        (tool,) = embedded(fn.content)["tools"]
        assert tool["content"].startswith(f'"""\n{tool_header}"""\n')


class TestFunctionFolders:
    def test_bundles_the_manifest_as_the_header_above_function_py(self, bundled):
        fn = bundled(
            "function:\n  title: Demo\n  global: true\n  # note\n  description: One line.\n",
            {"function.py": "class Filter:\n    A = 1\n", "page.html": "<p>x</p>\n"},
        )
        content = without_guide(fn.content)
        assert content.startswith(
            '"""\ntitle: Demo\nglobal: true\ndescription: One line.\n"""\n\nimport re as _re'
        )
        assert content.endswith("A = 1\n")  # the identity library is above the function's code

    def test_inlines_file_tokens_from_the_plugin_folder(self, bundled):
        code = 'PAGE = """{{file:page.html}}"""\n' + EVENT
        fn = bundled(FN, {"function.py": code, "page.html": "<p>x</p>\n"})
        assert 'PAGE = """<p>x</p>\n"""' in fn.content

    @pytest.mark.parametrize(
        ("manifest", "files", "error"),
        [
            (FN, {"function.py": "{{file:nope.html}}\n"}, r"nope\.html"),
            (FN + "  description: |\n    a\n    b\n", {"function.py": EVENT}, "one-line"),
            (FN, {}, r"no function\.py"),
            ("tool:\n  from: function\n", {}, "need a `function:` section"),
        ],
        ids=[
            "a missing file",
            "a value of two lines",
            "no function.py",
            "a tool without a function",
        ],
    )
    def test_refuses(self, bundled, manifest, files, error):
        with pytest.raises(OwppError, match=error):
            bundled(manifest, files)

    def test_loads_folders_and_flat_files_by_name_and_skips_an_empty_plugin(self, functions_dir):
        files = load_function_files(
            functions_dir(
                {
                    "demo/plugin.yaml": "function: {title: Demo, global: true}\n",
                    "demo/function.py": "class Filter:\n    pass\n",
                    "ev/plugin.yaml": FN,
                    "ev/function.py": EVENT,
                    "empty/plugin.yaml": "{}\n",
                    "notes/README.md": "Not a plugin.\n",
                    "flat.py": FILTER,
                }
            )
        )
        assert [(f.id, f.file, f.type, f.want_global) for f in files] == [
            ("demo", "demo/", "filter", True),
            ("ev", "ev/", "event", False),
            ("flat", "flat.py", "filter", False),
        ]


def test_a_function_with_a_tool_shared_py_and_templates_bundles_completely(tmp_path):
    (fn,) = load_function_files(sketch(tmp_path))
    assert fn.want_global is True
    for needle in (
        "class Filter:",
        'PAGE = plugin_template_text("page.html")',
        "<p>__GREETING__</p>",
        "def plugin_mount(",
        "def plugin_template_text(",
        "def plugin_config(",
    ):
        assert needle in fn.content, needle
    # No static/ folder: the template is rendered, never served as a file.
    assert "def plugin_static_serve(" not in fn.content
    assert "{{file:" not in fn.content
    # The Tool is its own bundle (tool.py), declared in plugin.yaml and installed by the
    # runtime appended to the function, not by code inside the function.
    assert fn.content.endswith("_plugin_start()\n")
    assert "class Tools:" not in above_runtime(fn.content)
    tool = embedded(fn.content)["tools"][0]
    assert tool["self"] is False
    assert tool["content"].startswith('"""\ntitle: Sketch\n')
    assert "class Tools:" in tool["content"] and "class Filter:" not in tool["content"]
    # Each bundle has the libraries its manifest asks for.
    for code in (fn.content, tool["content"]):
        assert "async def plugin_chat_update(" in code
    # shared.py is in front of both, after the header and before the code.
    for code, cls in ((fn.content, "class Filter:"), (tool["content"], "class Tools:")):
        assert 0 < code.index("def greeting(") < code.index(cls)
    # The tool carries the runtime with only the ids, so it can notice a disabled parent.
    assert tool["content"].endswith("_plugin_start()\n")
    for gone in (
        "def _install_tool(",
        "_LifecycleSink",
        "def _prune_tool(",
        "SHARE_TOOL",
    ):
        assert gone not in fn.content, gone


class TestFunctionTypes:
    def test_is_told_from_the_top_level_class_like_open_webui_does(self):
        assert function_type("class Filter:\n    pass\n") == ["filter"]
        assert function_type(EVENT) == ["event"]
        assert function_type("x = 1\n    class Filter:\n") == []  # nested: not a function class
        assert sorted(function_type("class Pipe:\n\nclass Action:\n")) == ["action", "pipe"]

    @pytest.mark.parametrize(
        ("manifest", "code", "error"),
        [
            (FN, "x = 1\n", "exactly one of class"),
            (FN, "class Filter:\n    pass\n" + EVENT, "exactly one of class"),
            (FN + "  global: true\n", EVENT, "only applies to filters and actions"),
        ],
        ids=["no class", "two classes", "a global event"],
    )
    def test_refuses(self, bundled, manifest, code, error):
        with pytest.raises(OwppError, match=error):
            bundled(manifest, {"function.py": code})

    def test_names_the_type_in_the_report(self):
        report = render_report([Result(id="a", file="a/", action="created", type="event")], False)
        assert "- event function `a`" in report


class TestManifestKeys:
    """A setting that is silently ignored (a typo) is worst when it is a security one."""

    @pytest.mark.parametrize(
        ("typo", "suggestion"),
        [
            ("statc", "static"),
            ("incldue", "include"),
            ("asset", "assets"),
            ("job", "jobs"),
            ("tools", "tool"),
            ("skill", "skills"),
        ],
    )
    def test_a_typo_is_refused_with_a_suggestion(self, bundled, typo, suggestion):
        with pytest.raises(
            OwppError, match=rf"unknown key `{typo}:`.*did you mean `{suggestion}:`"
        ):
            bundled(f"{FN}{typo}: {{}}\n", {"function.py": EVENT})

    def test_a_key_that_is_nothing_like_one_is_refused_without_a_guess(self, bundled):
        with pytest.raises(OwppError, match="unknown key `zzzzzz:`") as caught:
            bundled(FN + "zzzzzz: 1\n", {"function.py": EVENT})
        assert "did you mean" not in str(caught.value)

    def test_every_documented_key_is_accepted(self):
        assert set(MANIFEST_KEYS) == {
            "function",
            "tool",
            "skills",
            "artifacts",
            "models",
            "source",
            "include",
            "static",
            "assets",
            "jobs",
            "requires",
            "protocol",
        }

    @pytest.mark.parametrize(
        "line",
        ["", f'protocol: "{VERSION}"\n', 'protocol: "0.1"\n', "x-common: &c {a: 1}\n"],
        ids=["no protocol", "the current one", "an older one", "x- for anchors and notes"],
    )
    def test_loads_with(self, bundled, line):
        assert bundled(line + FN, {"function.py": EVENT}).type == "event"

    @pytest.mark.parametrize("value", ["0.2", '"1"', '"0.2.0"', '"protocol"', "true", "[0.2]"])
    def test_a_protocol_that_is_no_quoted_version_is_refused(self, bundled, value):
        with pytest.raises(OwppError, match=r"`protocol:` must be a quoted major.minor string"):
            bundled(f"protocol: {value}\n{FN}", {"function.py": EVENT})

    @pytest.mark.parametrize("value", ["0.11", "1.0"])
    def test_a_newer_protocol_is_refused(self, bundled, value):
        with pytest.raises(OwppError, match=rf"protocol {value} is newer than owpp supports"):
            bundled(f'protocol: "{value}"\n{FN}', {"function.py": EVENT})


class TestPlainClassLine:
    """The Open-WebUI community site finds a function's type by `class Event:`, so a bundle
    declares the class without bases and adds them afterwards."""

    BASE = (
        "class Base:\n    def hello(self):\n        return 'base'\n\n\n"
        "class {name}(Base):\n    def hello(self):\n        return 'own ' + super().hello()\n"
    )

    @pytest.mark.parametrize("name", ["Pipe", "Filter", "Action", "Event"])
    def test_the_class_has_its_bases_when_the_bundle_runs(self, bundled, name):
        code = bundled(FN, {"function.py": self.BASE.format(name=name)}).content
        assert f"\nclass {name}:\n" in code
        assert function_type(code) == [FUNCTION_TYPES[name]]
        module: dict = {"__name__": "demo"}
        exec(code, module)
        assert module[name]().hello() == "own base"
        assert module[name].__name__ == name
        # `owpp import` gives the bases back.
        restored = unbundle(code).code
        assert f"class {name}(Base):" in restored and "owpp_declared" not in restored

    def test_a_decorator_stays(self, bundled):
        source = "class Base:\n    pass\n\n\n@final\nclass Event(Base):\n    pass\n"
        code = bundled(FN, {"function.py": "from typing import final\n\n" + source}).content
        assert "@final\nclass Event:\n" in code
        exec(code, {"__name__": "demo"})

    def test_adds_nothing_for_a_class_without_bases(self, bundled):
        assert "owpp_declared" not in bundled(FN, {"function.py": EVENT}).content

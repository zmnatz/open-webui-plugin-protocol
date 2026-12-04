"""owpp.testing.plugin_source: a plugin's files imported as modules, each plugin with its own
shared.py and libraries."""

from __future__ import annotations

import sys

from conftest import sketch, write_tree

from owpp.testing import Harness, plugin_source


def two_plugins(tmp_path):
    """Two plugins whose shared.py both define NAME, differently."""
    for name in ("one", "two"):
        write_tree(
            tmp_path / name,
            {
                "plugin.yaml": "function:\n  title: T\n",
                "shared.py": f"NAME = {name!r}\n",
                "function.py": "from shared import NAME\n\nclass Filter:\n    name = NAME\n",
            },
        )
    return tmp_path / "one", tmp_path / "two"


def test_each_plugin_gets_its_own_shared_py(tmp_path):
    """Imported as `shared` by both, but one module would give the second plugin the first's."""
    one, two = two_plugins(tmp_path)
    a, b = plugin_source(one), plugin_source(two)
    assert (a.function.Filter.name, b.function.Filter.name) == ("one", "two")
    assert a.function.NAME is a.shared.NAME


def test_sys_modules_is_left_as_it_was(tmp_path):
    one, _ = two_plugins(tmp_path)
    before = {name: sys.modules.get(name) for name in ("shared", "owpp.lib")}
    plugin_source(one)
    assert {name: sys.modules.get(name) for name in ("shared", "owpp.lib")} == before


def test_the_libraries_carry_the_plugins_own_data(tmp_path):
    """A plugin may read its templates or config.yaml as it imports, so the
    libraries it imports are built as its bundle has them."""
    write_tree(
        tmp_path / "p",
        {
            "plugin.yaml": "function:\n  title: T\n",
            "config.yaml": "greeting: hi\n",
            "templates/page.html": "<p>page</p>\n",
            "function.py": (
                "from owpp.lib import plugin_config, plugin_template_text\n\n"
                'PAGE = plugin_template_text("page.html")\nGREETING = plugin_config()["greeting"]\n\n'
                "class Filter:\n    pass\n"
            ),
        },
    )
    src = plugin_source(tmp_path / "p")
    assert (src.function.PAGE, src.function.GREETING) == ("<p>page</p>\n", "hi")
    assert src.shared is None and src.tool is None


def test_shared_py_is_imported_once_per_bundle_like_open_webui_does(tmp_path):
    """The function and the tool are separate modules there, each with a copy of shared.py."""
    folder = sketch(tmp_path) / "sketch"
    (folder / "tests").mkdir()
    with Harness():
        src = plugin_source(folder / "tests")  # any path inside the plugin
    assert src.function and src.tool and src.shared and src.tool_shared
    assert src.shared is not src.tool_shared
    assert src.function.greeting is src.shared.greeting
    assert src.tool.greeting is src.tool_shared.greeting
    assert "__GREETING__" in src.function.PAGE


def test_a_sandbox_tool_is_imported_with_shared_py_and_its_libraries(tmp_path):
    """tool.py of a `sandbox: true` tool is the real tool, which the function runs: it gets
    shared.py and the libraries of `tool.include`, as any tool does."""
    write_tree(
        tmp_path / "p",
        {
            "plugin.yaml": "function:\n  title: T\n"
            "tool:\n  id: p\n  sandbox: true\n  include: [chat_data]\n",
            "shared.py": "GREETING = 'hi'\n",
            "function.py": "from owpp.lib import PluginToolCalls\n\n"
            "class Filter(PluginToolCalls):\n    pass\n",
            "tool.py": "from shared import GREETING\nfrom owpp.lib import plugin_chat_read\n\n"
            "class Tools:\n    async def hi(self) -> str:\n        return GREETING\n",
        },
    )
    src = plugin_source(tmp_path / "p")
    assert src.tool_shared.GREETING == "hi"
    assert "plugin_chat_read" in vars(sys.modules[f"{src.tool.__name__}_lib"])

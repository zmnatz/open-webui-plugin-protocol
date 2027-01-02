"""What the bundler puts above a plugin's code: shared.py and the built-in libraries, in place of
the imports that name them."""

from __future__ import annotations

import re

import pytest
from conftest import EVENT, FN, TOOLS, above_runtime, tool_code

from owpp.errors import OwppError
from owpp.layout import without_guide


class TestSharedPy:
    def test_shared_py_goes_in_front_of_function_and_tool_in_a_fixed_order(self, bundled):
        fn = bundled(
            FN + "tool:\n  id: t\n  title: T\ninclude: [routes]\n",
            {
                "shared.py": "SHARED = 1\n",
                "function.py": "class Filter:\n    pass\n",
                "tool.py": TOOLS,
            },
        )
        code = above_runtime(fn.content)
        at = code.index
        # header, then the built-in library, then shared.py, then function.py
        assert code.startswith('"""\ntitle: T')
        assert at("def plugin_mount(") < at("SHARED = 1") < at("class Filter:")
        tool = tool_code(fn)
        assert tool.startswith('"""\ntitle: T\n"""\n')
        assert tool.index("SHARED = 1") < tool.index("class Tools:")
        assert "def plugin_mount(" not in tool  # include applies to the function only

    def test_from_shared_imports_are_removed_once_shared_py_is_inlined(self, bundled):
        """`from shared import NAME` is a real import for the editor and the tests; in the bundle
        shared.py is already above the file, so the line goes, however many lines it spans."""
        fn = bundled(
            FN + "tool:\n  id: t\n  title: T\n",
            {
                "shared.py": "import json\n\nSHARED = 1\nOTHER = json.dumps(2)\n",
                "function.py": "# top\nfrom shared import SHARED\n\nclass Filter:\n    x = SHARED\n",
                "tool.py": "from shared import (\n    OTHER,\n    SHARED,\n)\n\nclass Tools:\n    y = OTHER\n",
            },
        )
        tool = tool_code(fn)
        for code in (fn.content, tool):
            assert "from shared" not in code and "    OTHER,\n" not in code
            plugin_class = "class Filter:" if "class Filter:" in code else "class Tools:"
            assert code.index("SHARED = 1") < code.index(plugin_class)
        assert "# top\n\nclass Filter:" in fn.content
        assert "\n\nclass Tools:" in tool

    @pytest.mark.parametrize(
        ("source", "error"),
        [
            ("from shared import SHARED as S\n", r"function\.py:1: .*`as`"),
            ("import shared\n", r"function\.py:1: .*`from shared import NAME`"),
            ("def f():\n    from shared import SHARED\n", r"function\.py:2: .*top level"),
            ("from shared import *\n", r"function\.py:1: .*import \*`: name what you use"),
            (
                "from shared import MISSING\n",
                r"function\.py:1: .*MISSING.*not defined in shared\.py",
            ),
            ("from shared import SHARED\nSHARED = 2\n", r"function\.py:2: .*SHARED.*shared\.py"),
            ("def SHARED():\n    pass\n", r"function\.py:1: .*SHARED.*shared\.py"),
            ("from tool import X\n", r"function\.py:1: .*tool\.py.*separate.*shared\.py"),
            ("import tool\n", r"function\.py:1: .*tool\.py.*separate.*shared\.py"),
            ("from . import tool\n", r"function\.py:1: .*tool\.py.*separate.*shared\.py"),
            ("from .tool import X\n", r"function\.py:1: .*tool\.py.*separate.*shared\.py"),
            ("from .helpers import X\n", r"function\.py:1: a relative import has no package"),
        ],
    )
    def test_refuses_imports_that_would_break_once_flattened(self, bundled, source, error):
        """The bundler removes `from shared import` lines; each refused form would leave a name
        undefined, or import something that is not there, once the files are one module."""
        with pytest.raises(OwppError, match=error):
            bundled(FN, {"shared.py": "SHARED = 1\n", "function.py": source})

    @pytest.mark.parametrize(
        "source",
        [
            "from os.path import join as SHARED\n",
            "for SHARED in range(2):\n    pass\n",
            "with open(__file__) as SHARED:\n    pass\n",
            "try:\n    pass\nexcept Exception as SHARED:\n    pass\n",
            "if (SHARED := 3):\n    pass\n",
            "def f():\n    global SHARED\n    SHARED = 2\n",
            "match 1:\n    case SHARED:\n        pass\n",
            "from json import loads as SHARED\nfrom shared import SHARED\n",
        ],
    )
    def test_any_binding_of_a_shared_py_name_is_refused(self, bundled, source):
        """Not only an assignment or a def: every way a module binds a name would replace
        shared.py's once the two are one module."""
        with pytest.raises(OwppError, match=r"SHARED is defined in shared\.py and bound here too"):
            bundled(FN, {"shared.py": "SHARED = 1\n", "function.py": source})

    def test_a_name_shared_py_imports_may_be_imported_here_too(self, bundled):
        """The same module, imported in both: one object, nothing replaced."""
        bundled(
            FN,
            {
                "shared.py": "import json\n\nX = json\n",
                "function.py": "import json\n\nclass Filter:\n    j = json\n",
            },
        )

    def test_tool_py_cannot_import_from_function_py(self, bundled):
        """They are separate modules in Open-WebUI, so the import would find nothing."""
        with pytest.raises(OwppError, match=r"tool\.py:1: .*function\.py.*separate.*shared\.py"):
            bundled(
                FN + "tool:\n  id: t\n  title: T\n",
                {
                    "function.py": "class Filter:\n    pass\n",
                    "tool.py": "from function import Filter\n\nclass Tools:\n    pass\n",
                },
            )

    def test_from_shared_without_a_shared_py(self, bundled):
        """There is nothing to put above the file, so the name would be undefined."""
        with pytest.raises(OwppError, match=r"function\.py:1: .*no shared\.py"):
            bundled(FN, {"function.py": "from shared import X\n"})

    def test_future_imports_move_above_the_libraries_and_shared_py(self, bundled):
        fn = bundled(
            FN + "include: [jobs]\n",
            {
                "shared.py": "SHARED = 1\n",
                "function.py": "# c\nfrom __future__ import annotations\n\nclass Event:\n    pass\n",
            },
        )
        c = fn.content
        assert c.count("from __future__ import annotations") == 1
        assert 0 < c.index("from __future__") < c.index("import asyncio as _asyncio")
        assert c.index("from __future__") < c.index("SHARED = 1")

    @pytest.mark.parametrize(
        ("source", "error"),
        [
            (
                "class Filter:\n    m = plugin_mount\n",
                r"function\.py:2: plugin_mount is used without importing it: add "
                r"`from owpp\.lib import plugin_mount` \(`owpp migrate`",
            ),
            (
                "class Filter:\n    x = SHARED\n",
                r"function\.py:2: SHARED is shared\.py's, used without importing it: add "
                r"`from shared import SHARED` \(`owpp migrate`",
            ),
            (
                "class Filter:\n    x = json.dumps(1)\n",
                r"function\.py:2: json is imported in shared\.py, not here: import it",
            ),
        ],
    )
    def test_refuses_names_used_without_their_import(self, bundled, source, error):
        """Before protocol 0.5 a plugin used them as globals. Bundled they would still be there,
        but the file would not read as Python on its own; owpp migrate adds the imports."""
        with pytest.raises(OwppError, match=error):
            bundled(
                FN + "include: [routes]\n",
                {"shared.py": "import json\n\nSHARED = 1\n", "function.py": source},
            )


class TestLibraries:
    def test_owpp_lib_imports_are_removed_and_their_libraries_are_inlined_above(self, bundled):
        """`from owpp.lib import NAME` resolves for an editor and tests; Open-WebUI has no owpp,
        so the line goes and the library is already in the bundle, from shared.py too."""
        fn = bundled(
            FN + "include: [routes, chat_data]\n",
            {
                "shared.py": "from owpp.lib import plugin_chat_read\n\nREAD = plugin_chat_read\n",
                "function.py": "from owpp.lib import (\n    plugin_mount,\n)\n\nclass Filter:\n    m = plugin_mount\n",
            },
        )
        c = fn.content
        assert "from owpp" not in c and "from ." not in c
        assert c.index("def plugin_mount(") < c.index("READ = ") < c.index("class Filter:")

    @pytest.mark.parametrize(
        ("source", "error"),
        [
            ("from owpp.lib import plugin_mount as m\n", r"function\.py:1: .*`as`"),
            ("import owpp.lib\n", r"function\.py:1: .*`from owpp\.lib import NAME`"),
            ("from owpp import lib\n", r"function\.py:1: .*`from owpp\.lib import NAME`"),
            ("from owpp.runtime.lib.plugin_core import plugin_app\n", r"function\.py:1: .*owpp"),
            ("def f():\n    from owpp.lib import plugin_app\n", r"function\.py:2: .*top level"),
            ("from owpp.lib import *\n", r"function\.py:1: .*name what you use"),
            ("from owpp.lib import nope\n", r"function\.py:1: owpp\.lib has no nope"),
            (
                "from owpp.lib import plugin_chat_read\n",
                r"function\.py:1: plugin_chat_read is from the chat_data library.*include",
            ),
            (
                "from owpp.lib import plugin_ensure\n",
                r"function\.py:1: plugin_ensure is the plugin runtime's.*tool or skills",
            ),
        ],
    )
    def test_refuses_owpp_imports_that_would_break_once_flattened(self, bundled, source, error):
        """owpp is not installed in Open-WebUI: only a top-level `from owpp.lib import NAME`,
        for a name whose library is in the bundle, can be removed and still work."""
        with pytest.raises(OwppError, match=error):
            bundled(FN + "include: [routes]\n", {"function.py": source})

    def test_a_tool_checks_its_imports_against_its_own_include(self, bundled):
        """The tool is its own bundle, with the libraries `tool.include` asks for."""
        files = {
            "function.py": "class Filter:\n    pass\n",
            "tool.py": "from owpp.lib import plugin_chat_read\n\nclass Tools:\n    pass\n",
        }
        with pytest.raises(OwppError, match=r"tool\.py:1: .*chat_data.*tool\.include"):
            bundled(FN + "include: [chat_data]\ntool:\n  id: t\n", files)
        bundled(FN + "tool:\n  id: t\n  include: [chat_data]\n", files)

    def test_tool_include_applies_to_the_tool_bundle_only(self, bundled):
        fn = bundled(
            FN + "include: [routes]\ntool:\n  id: t\n  title: T\n  include: [chat_data]\n",
            {"function.py": "class Filter:\n    pass\n", "tool.py": TOOLS},
        )
        code = above_runtime(fn.content)
        tool = tool_code(fn)
        assert "def plugin_mount(" in code and "def plugin_chat_read(" not in code
        assert "async def plugin_chat_read(" in tool and "def plugin_mount(" not in tool
        assert "include:" not in tool  # not written into the tool's header

    def test_inserts_the_vendored_libraries_after_the_header_live_reload_first(self, bundled):
        fn = bundled(FN + "include: [shared_assets, live_reload]\n", {"function.py": EVENT})
        c = fn.content
        assert c.startswith('"""\ntitle: T\n"""\n')
        lr, sa = c.index("end live reload block"), c.index("end shared asset block")
        assert 0 < lr < sa < c.index("class Event:")
        assert "Copy everything below this header" not in c
        assert re.search(r"ASSET_IMPL_VERSION = \d+", c)

    def test_does_not_insert_a_library_the_code_already_carries(self, bundled):
        code = "class Event:\n    pass\n# ===== end shared asset block =====\n"
        fn = bundled(FN + "include: [shared_assets]\n", {"function.py": code})
        assert fn.content.count("end shared asset block") == 1

    def test_inserts_routes_and_jobs_once_each_with_their_public_names(self, bundled):
        fn = bundled(FN + "include: [jobs, routes, chat_data]\n", {"function.py": EVENT})
        for name in (
            "def plugin_mount(",
            "async def plugin_require_active(",
            "async def plugin_claim(",
            "def plugin_every(",
            "def plugin_spawn(",
            "async def plugin_chat_read(",
        ):
            assert fn.content.count(name) == 1, name

    def test_core_is_above_the_libraries_that_use_it_and_not_in_other_bundles(self, bundled):
        fn = bundled(FN + "include: [jobs, routes]\n", {"function.py": EVENT})
        c = without_guide(fn.content)
        assert c.count("end plugin core library") == 1
        assert c.index("end plugin core library") < c.index("def plugin_mount(")
        assert c.index("end plugin core library") < c.index("async def plugin_claim(")
        solo = bundled(FN + "include: [chat_data]\n", {"function.py": EVENT})
        assert "end plugin core library" not in solo.content

    @pytest.mark.parametrize(
        ("name", "error"),
        [
            ("nope", "unknown include nope"),
            ("live_reload", "needs shared_assets"),
            ("assets", "needs an assets/ folder"),
            ("config", r"include: config needs a config\.yaml"),
            ("static", "include: static needs a static/ folder"),
            ("templates", "include: templates needs a templates/ folder"),
        ],
    )
    def test_a_library_that_cannot_work_is_refused(self, bundled, name, error):
        with pytest.raises(OwppError, match=error):
            bundled(f"{FN}include: [{name}]\n", {"function.py": EVENT})

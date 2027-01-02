"""The tool and the skills in a bundle: what the function carries for its runtime to install, the
valves that it gets for that, and the stub of a tool for Open-WebUI's tool sandbox."""

from __future__ import annotations

import asyncio
import inspect
import json
import re

import pytest
from conftest import FN, TOOLS, above_runtime, embedded, tool_code

from owpp.bundle import load_function_files, parse_skill
from owpp.embedding import runtime_start
from owpp.errors import OwppError
from owpp.sandbox import sandbox_problem
from owpp.unbundle import unbundle

FILTER_CLASS = "class Filter:\n    pass\n"


class TestTool:
    def test_a_tool_only_plugin_is_a_stub_parent_plus_the_runtime(self, bundled):
        fn = bundled(
            "function:\n  title: Viz\n  global: true\ntool:\n  access: public\n  title: Viz Tool\n",
            {"tool.py": 'class Tools:\n    note = "quote \\" and \\\\"\n'},
        )
        assert fn.id == "viz"
        assert fn.want_global is True
        assert fn.content.startswith('"""\ntitle: Viz\nglobal: true\n"""\n')
        assert "class Filter:" in fn.content
        assert fn.content.endswith("_plugin_start()\n")
        tool = embedded(fn.content)["tools"][0]
        assert (tool["id"], tool["access"], tool["self"]) == ("viz", "public", False)
        assert tool["content"].startswith('"""\ntitle: Viz Tool\n"""\n')
        assert 'quote \\" and \\\\' in tool["content"]

    def test_the_stub_parent_has_only_the_valves_that_apply(self, bundled):
        fn = bundled(
            FN + "tool:\n  id: t\n  valves: {level: strict}\n",
            {"tool.py": TOOLS, "skills/s/SKILL.md": "body\n"},
        )
        for v in ("INSTALL_TOOLS", "INSTALL_SKILLS", "TOOL_VALVES"):
            assert f"{v}:" in fn.content, v
        assert embedded(fn.content)["tools"][0]["valves"] == {"level": "strict"}

    def test_skills_only_has_no_tool_valves(self, bundled):
        sk = bundled(FN, {"skills/s/SKILL.md": "body\n"})
        assert "INSTALL_SKILLS:" in sk.content
        assert "INSTALL_TOOLS:" not in sk.content and "TOOL_VALVES:" not in sk.content

    def test_a_tool_gets_the_runtime_with_only_the_ids_to_remove(self, bundled):
        tool = tool_code(
            bundled(
                FN + "tool:\n  id: t\n  title: T\n",
                {"tool.py": TOOLS, "skills/s/SKILL.md": "x\n"},
            )
        )
        assert tool.endswith("_plugin_start()\n")
        assert embedded(tool) == {
            "tools": [{"id": "t"}],
            "skills": [{"id": "s"}],
            "artifacts": [],
            "prompts": [],
            "models": [],
        }

    def test_the_tool_can_reuse_the_functions_own_bundle(self, bundled):
        fn = bundled(
            "function:\n  title: Draw\ntool:\n  id: Draw_Tool\n  from: function\n",
            {"function.py": "class Filter:\n    pass\n\nclass Tools:\n    pass\n"},
        )
        tool = embedded(fn.content)["tools"][0]
        assert (tool["id"], tool["self"], tool["content"]) == ("draw_tool", True, None)
        assert "class Tools:" in fn.content

    @pytest.mark.parametrize(
        ("line", "error"),
        [
            ("valves: [1]", r"tool\.valves must be a map"),
            ("sandbox: yes please", r"tool\.sandbox must be true, false or auto"),
            ("from: function\n  sandbox: auto", r"`sandbox: auto` needs its own tool\.py"),
        ],
    )
    def test_a_setting_that_cannot_work_is_refused(self, bundled, line, error):
        files = {"function.py": FILTER_CLASS + "\n" + TOOLS}
        if "from:" not in line:
            files["tool.py"] = TOOLS
        with pytest.raises(OwppError, match=error):
            bundled(f"{FN}tool:\n  id: t\n  {line}\n", files)


class TestValves:
    """The valves that the runtime reads, in the Valves form of each function that installs
    something."""

    OWN_VALVES = (
        "from pydantic import BaseModel, Field\n\n"
        "class Filter:\n"
        "    class Valves(BaseModel):\n"
        '        ACCESS_GROUPS: str = Field(default="mine", description="mine")\n'
        "        OTHER: int = 1\n"
    )

    def test_a_function_with_its_own_valves_gets_the_ones_the_runtime_reads(self, bundled):
        """Not only a generated parent: the runtime reads INSTALL_* and SHARE_WITH_ADMINS for any
        function that installs something, so its Valves form must show them. A valve the
        function declares stays as the author wrote it."""
        code = above_runtime(
            bundled(
                FN + "tool:\n  id: t\n  title: T\n",
                {"function.py": self.OWN_VALVES, "tool.py": TOOLS},
            ).content
        )
        for name in ("INSTALL_TOOLS", "TOOL_VALVES", "SHARE_WITH_ADMINS"):
            assert code.count(f"{name}: ") == 1
        assert "INSTALL_SKILLS" not in code and "INSTALL_ARTIFACTS" not in code
        assert code.count("ACCESS_GROUPS: ") == 1 and 'default="mine"' in code
        assert "OTHER: int = 1" in code
        compile(code, "function.py", "exec")

    def test_a_function_without_a_valves_class_gets_one(self, bundled):
        code = above_runtime(
            bundled(
                FN + "tool:\n  id: t\n  title: T\n",
                {
                    "function.py": "from pydantic import BaseModel, Field\n\nclass Filter:\n    pass\n",
                    "tool.py": TOOLS,
                },
            ).content
        )
        assert "class Valves(BaseModel):" in code and "INSTALL_TOOLS: bool" in code
        compile(code, "function.py", "exec")

    def test_a_function_that_installs_nothing_keeps_its_valves(self, bundled):
        code = bundled(FN, {"function.py": self.OWN_VALVES}).content
        assert "INSTALL_" not in code and "SHARE_WITH_ADMINS" not in code


class TestSandbox:
    SANDBOX = FN + "tool:\n  id: t\n  title: T\n  sandbox: true\n"

    MAKES_CALLS = (
        "from owpp.lib import PluginToolCalls\n\nclass Filter(PluginToolCalls):\n    pass\n"
    )

    AUTO = FN + "tool:\n  id: t\n  title: T\n  sandbox: auto\n"

    AUTO_TOOL = (
        "from shared import SHARED\n\nclass Tools:\n"
        '    async def hello(self, name: str) -> str:\n        """Say hello."""\n'
        "        return name * SHARED\n"
    )

    ONE_CALL = "class Tools:\n    async def a(self): ...\n"

    def test_a_sandbox_tool_installs_a_stub_of_tool_py(self, bundled):
        """Open-WebUI's tool sandbox cannot reach the server, so `sandbox: true` installs a stub:
        each method keeps its parameters and docstring, drops the `__name__` ones Open-WebUI fills
        in, and answers that its call is recorded. The stub has no runtime and no libraries."""
        stub = tool_code(
            bundled(
                self.SANDBOX,
                {
                    "function.py": self.MAKES_CALLS,
                    "tool.py": "from typing import Any\n\nclass Tools:\n"
                    "    async def hello(self, name: str, n: int = 1, __user__: dict | None = None,\n"
                    "                    tags: list[Any] | None = None) -> str:\n"
                    '        """Say hello."""\n'
                    "        return name * n\n"
                    "    def _helper(self):\n        return 1\n",
                },
            )
        )
        assert stub.startswith('"""\ntitle: T\n"""\n')
        assert runtime_start(stub) < 0 and "end plugin identity library" not in stub
        ns: dict = {}
        exec(stub, ns)
        hello = ns["Tools"].hello
        assert list(inspect.signature(hello).parameters) == ["self", "name", "n", "tags"]
        assert hello.__doc__ == "Say hello."
        assert not hasattr(ns["Tools"], "_helper")
        answer = asyncio.run(ns["Tools"]().hello("x"))
        assert answer["owpp_call"] == "recorded"
        assert answer["tool"] == "t"
        assert "Do not make this call again" in answer["note"]

    def test_a_sandbox_tool_keeps_its_valves_in_the_stub(self, bundled):
        """The valves stay on the installed tool, so an admin sets them there as on any tool, and
        the stub still loads in the tool sandbox."""
        stub = tool_code(
            bundled(
                self.SANDBOX,
                {
                    "function.py": self.MAKES_CALLS,
                    "tool.py": "from pydantic import BaseModel, Field\n\nclass Tools:\n"
                    "    class Valves(BaseModel):\n"
                    '        KEY: str = Field(default="", description="The key.")\n'
                    "    def __init__(self):\n        self.valves = self.Valves()\n"
                    "    async def hello(self) -> str:\n        return self.valves.KEY\n",
                },
            )
        )
        ns: dict = {}
        exec(stub, ns)
        assert ns["Tools"]().valves.KEY == ""
        assert sandbox_problem(stub) is None  # it loads in Open-WebUI's tool sandbox

    def test_the_function_carries_the_real_tool_with_shared_py_and_its_libraries(self, bundled):
        """The function makes the calls with the real tool.py, bundled as any tool is: shared.py
        and `tool.include` included, but no runtime. It gets the tool_calls library for it."""
        code = above_runtime(
            bundled(
                FN + "tool:\n  id: t\n  title: T\n  sandbox: true\n  include: [chat_data]\n",
                {
                    "shared.py": "SHARED = 1\n",
                    "function.py": self.MAKES_CALLS,
                    "tool.py": "from shared import SHARED\nfrom owpp.lib import plugin_chat_read\n\n"
                    "class Tools:\n    async def hello(self) -> int:\n        return SHARED\n",
                },
            ).content
        )
        assert "# end plugin tool calls library" in code
        real = json.loads(
            json.loads(re.search(r"^_TOOL_CALLS = _json\.loads\((.*)\)$", code, re.M)[1])
        )
        assert real["tool"] == "t"
        assert "SHARED = 1" in real["code"] and "async def plugin_chat_read(" in real["code"]
        assert runtime_start(real["code"]) < 0

    def test_the_real_tools_libraries_leave_the_functions_alone(self, bundled):
        """The real tool's code is data in the function: its libraries' end lines do not hide
        the function's own libraries from `owpp import`."""
        own = unbundle(
            bundled(
                self.SANDBOX + "include: [routes]\n",
                {
                    "function.py": self.MAKES_CALLS,
                    "tool.py": "class Tools:\n    async def a(self): ...\n",
                },
            ).content
        )
        assert {"routes", "tool_calls", "identity"} <= set(own.found)

    def test_a_name_the_stub_does_not_have_is_refused(self, bundled):
        """The stub keeps only what tool.py imports from typing and pydantic, so an annotation
        that names anything else would be undefined in it."""
        with pytest.raises(OwppError, match=r"tool\.py:4: `Box` is not in the stub tool"):
            bundled(
                self.SANDBOX,
                {
                    "shared.py": "class Box:\n    pass\n",
                    "function.py": self.MAKES_CALLS,
                    "tool.py": "from shared import Box\n\nclass Tools:\n"
                    "    async def hello(self, box: Box) -> str:\n        return ''\n",
                },
            )

    def test_a_filter_with_its_own_hooks_makes_the_calls_with_the_two_functions(self, bundled):
        assert (
            bundled(
                self.SANDBOX,
                {
                    "function.py": "from owpp.lib import plugin_tool_calls, plugin_tool_results\n\n"
                    "class Filter:\n"
                    "    async def request(self, body):\n        return await plugin_tool_calls(body)\n"
                    "    async def outlet(self, body):\n        return await plugin_tool_results(body)\n",
                    "tool.py": "class Tools:\n    async def a(self): ...\n",
                },
            ).type
            == "filter"
        )

    def test_an_auto_tool_has_the_real_tool_and_the_stub(self, bundled):
        """`sandbox: auto` bundles both forms for the runtime to choose from. The real tool is
        bundled as any tool is, with the runtime and shared.py. The stub has neither and loads in
        the tool sandbox."""
        tool = embedded(
            bundled(
                self.AUTO,
                {
                    "shared.py": "SHARED = 2\n",
                    "function.py": self.MAKES_CALLS,
                    "tool.py": self.AUTO_TOOL,
                },
            ).content
        )["tools"][0]
        real, stub = tool["content"], tool["stub"]
        assert "SHARED = 2" in real and "return name * SHARED" in real
        assert real.endswith("_plugin_start()\n")
        assert runtime_start(stub) < 0 and "SHARED" not in stub
        assert sandbox_problem(stub) is None
        assert "run" not in tool  # the function holds the real code for the stub's calls

    @pytest.mark.parametrize("manifest", [SANDBOX, AUTO], ids=["true", "auto"])
    @pytest.mark.parametrize(
        ("function_py", "error"),
        [
            (FILTER_CLASS, r"Filter to make its calls"),
            ("class Pipe:\n    pass\n", r"needs the function to be a Filter"),
        ],
        ids=["a filter that does not make them", "not a filter"],
    )
    def test_the_function_must_make_the_calls(self, bundled, manifest, function_py, error):
        """Nothing else makes the calls of a stub: without them every call stays unmade."""
        with pytest.raises(OwppError, match=error):
            bundled(manifest, {"function.py": function_py, "tool.py": self.ONE_CALL})

    @pytest.mark.parametrize("manifest", [SANDBOX, AUTO], ids=["true", "auto"])
    def test_without_function_py_the_generated_parent_makes_the_calls(self, bundled, manifest):
        fn = bundled(manifest, {"tool.py": self.ONE_CALL})
        assert "(owpp_declared, PluginToolCalls)" in fn.content


class TestSkills:
    def test_skills_read_name_description_and_access_from_the_front_matter(self, bundled):
        visualize = "---\nname: Visualize\ndescription: Draw it.\naccess: public\n---\n# Body\n"
        fn = bundled(
            "function:\n  title: Viz\n",
            {"skills/visualize/SKILL.md": visualize, "skills/other/SKILL.md": "No front matter\n"},
        )

        def md(text):
            return [{"path": "SKILL.md", "content": text}]

        assert embedded(fn.content)["skills"] == [
            {
                "id": "other",
                "name": "other",
                "description": "",
                "access": "private",
                "files": md("No front matter\n"),
            },
            {
                "id": "visualize",
                "name": "Visualize",
                "description": "Draw it.",
                "access": "public",
                "files": md(visualize),
            },
        ]

    def test_a_skill_folder_keeps_its_supporting_files_binary_ones_as_base64(self, bundled):
        fn = bundled(
            "function:\n  title: Viz\n",
            {
                "skills/big/SKILL.md": "---\nname: Big\n---\n# Body\n",
                "skills/big/references/palette.md": "colours\n",
                "skills/big/templates/a.js": "// a\n",
                "skills/big/logo.bin": bytes([0xFF, 0xFE, 0x00, 0x80]),
            },
        )
        (skill,) = embedded(fn.content)["skills"]
        assert [(f["path"], f.get("encoding", "utf8")) for f in skill["files"]] == [
            ("SKILL.md", "utf8"),
            ("logo.bin", "base64"),
            ("references/palette.md", "utf8"),
            ("templates/a.js", "utf8"),
        ]
        assert skill["files"][0]["content"] == "---\nname: Big\n---\n# Body\n"  # front matter kept

    def test_symlinks_in_a_skill_folder_are_not_followed(self, functions_dir, tmp_path):
        secret = tmp_path / "secret.txt"
        secret.write_text("secret")
        plugins = functions_dir({"viz/plugin.yaml": FN, "viz/skills/s/SKILL.md": "x\n"})
        (plugins / "viz/skills/s/leak.txt").symlink_to(secret)
        (fn,) = load_function_files(plugins)
        assert [f["path"] for f in embedded(fn.content)["skills"][0]["files"]] == ["SKILL.md"]

    def test_parse_skill_reads_front_matter(self):
        fm, body = parse_skill("x", "---\nname: a\n---\nbody\n")
        assert fm == {"name": "a"} and body == "body\n"
        with pytest.raises(OwppError, match="not valid YAML"):
            parse_skill("x", "---\nname: [a\n---\nbody\n")

    def test_refuses_a_bad_skill_id_and_a_missing_skill_md(self, bundled, functions_dir):
        with pytest.raises(OwppError, match="skill id"):
            bundled(FN, {"skills/Bad Id/SKILL.md": "x"})
        empty = functions_dir({"viz/plugin.yaml": FN})
        (empty / "viz" / "skills" / "empty").mkdir(parents=True)
        with pytest.raises(OwppError, match=r"SKILL\.md is missing"):
            load_function_files(empty)

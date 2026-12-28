"""The guide at the top of each bundle (owpp.guide): its place, that what it says is true of the
code below it, and that import and the comparison see past it."""

from __future__ import annotations

import ast

import pytest
from conftest import (
    check_searches,
    embedded,
    fake_fetcher,
    read_guide,
    sketch,
    with_imports,
    write_tree,
)

from owpp import __version__
from owpp.bundle import bundle_function, load_function_files, parse_frontmatter
from owpp.check import bundle_parts, check_bundle
from owpp.compare import compare
from owpp.importer import import_code
from owpp.layout import GUIDE_END, GUIDE_START, without_guide
from owpp.openwebui import upgrade_source
from owpp.sources import Sources
from owpp.unbundle import unbundle
from owpp.versioning import unbumped

FILTER = "class Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n"
TOOL = (
    'class Tools:\n    async def hello(self) -> str:\n        """Hello."""\n        return "hi"\n'
)
GIT = "https://github.com/someone/plugins.git"
SHA = "917c88f3029c0c6500139ba7b7b061f358d8aaea"
SOURCE = f"source: {{git: '{GIT}', ref: {SHA}}}\n"


@pytest.fixture
def bundle(tmp_path):
    """The bundle of a plugin `demo` with these files (`upstream` is what git holds)."""

    def make(files: dict[str, str], upstream: dict[str, str] | None = None) -> str:
        files = {"plugin.yaml": "function: {title: T}\n"} | files
        write_tree(tmp_path / "plugins" / "demo", files)
        with Sources(fake_fetcher(upstream)) as sources:
            return bundle_function(sources.resolve(tmp_path / "plugins" / "demo"))

    return make


def words(guide: str) -> str:
    """The guide's text without its line breaks."""
    return " ".join(line.removeprefix("#").strip() for line in guide.splitlines())


# ---- its place ----------------------------------------------------------------------------


def test_it_is_comments_between_the_header_and_the_future_lines(bundle):
    code = bundle(
        {
            "plugin.yaml": "function: {title: T, description: Does it.}\ninclude: [events]\n",
            "function.py": "from __future__ import annotations\n\n"
            + with_imports("class Event(PluginEvents):\n    pass\n"),
        }
    )
    header = '"""\ntitle: T\ndescription: Does it.\n"""\n'
    assert code.startswith(header + GUIDE_START)
    assert f"{GUIDE_END}from __future__ import annotations\n" in code
    assert parse_frontmatter(code) == {"title": "T", "description": "Does it."}
    assert "\nclass Event:\n" in code  # the line that the community site looks for
    assert check_bundle(code) is None


def test_a_small_plugin_gets_a_short_one(bundle):
    guide = check_searches(bundle({"function.py": FILTER}))
    assert guide.parts == {
        "identity library": "owpp",
        "managed library": "owpp",
        "function.py": "PLUGIN",
    }
    assert len(guide.text.splitlines()) < 50
    assert "Open-WebUI calls its inlet." in words(guide.text)


def test_the_same_input_gives_the_same_text_with_no_path_of_this_machine(tmp_path):
    a, b = (load_function_files(sketch(tmp_path / name))[0].content for name in "ab")
    assert a == b
    assert str(tmp_path) not in a


def test_open_webui_stores_it_unchanged(tmp_path):
    """Its rewrite of `from config` and the like on saving does not touch the guide's own words."""
    code = load_function_files(sketch(tmp_path))[0].content
    assert read_guide(upgrade_source(code)).text == read_guide(code).text


# ---- what it says -------------------------------------------------------------------------


def test_every_part_of_the_function_and_of_its_tool(tmp_path):
    (fn,) = load_function_files(sketch(tmp_path))
    (_, function), (_, tool) = bundle_parts(fn)
    guide = check_searches(function)
    mine = [name for name, whose in guide.parts.items() if whose == "PLUGIN"]
    assert mine == ["shared.py", "function.py"]
    text = words(guide.text)
    assert "A small plugin with every part." in text
    assert f"uvx owpp@{__version__} bundle sketch" in text
    assert "The tool sketch, for every user." in text or 'sketch "Sketch", for every user' in text
    assert "templates/page.html" in text and "config.yaml" in text
    short = check_searches(tool)
    assert [n for n, whose in short.parts.items() if whose == "PLUGIN"] == ["shared.py", "tool.py"]
    assert "WHAT IT ADDS" not in short.text and "HOW TO CHECK A CHANGE" not in short.text


def test_the_table_names_what_the_file_carries_as_json(bundle):
    code = bundle(
        {
            "function.py": "import subprocess\n" + FILTER,
            "plugin.yaml": "function: {title: T}\n"
            "tool: {id: t, title: T, description: Not os.popen( but near.}\n"
            "static: {prefix: /pickle}\n",
            "tool.py": "import httpx\n\n\n" + TOOL,
            "skills/web/SKILL.md": "---\nname: web\ndescription: d\n---\nUse EVAL( here.\n",
            "static/a.js": 'fetch("/x")\n',
            "templates/a.html": '<script src="https://x.example/a.js"></script>\n',
        }
    )
    table = check_searches(code).table
    assert table["subprocess"] == ["function.py"]
    assert table["eval("] == ["skill web"]
    assert table["pickle"] == ["static library"]  # its prefix, not a file
    assert "tool t" in table["httpx"] and "static/a.js" in table["fetch("]
    assert table["<script"] == ["templates/a.html"]
    assert table["os.popen"] == ["tool t"]  # its header, not its guide
    assert table["ctypes"] == []  # which the tool's own guide names
    tool = embedded(code)["tools"][0]["content"]
    assert check_searches(tool).table["os.popen"] == ["docstring header"]


def test_a_plugin_with_no_code_of_its_own_points_at_its_json(bundle):
    guide = check_searches(bundle({"prompts/p.md": "Hi\n"}))
    assert guide.parts["function.py"] == "owpp"
    assert "Read that first" in words(guide.text) and "prompt p" in guide.text


def test_many_files_of_a_folder_are_one_place(bundle):
    files = {f"templates/{i}.html": "<script></script>\n" for i in range(9)}
    guide = check_searches(bundle({"function.py": FILTER, "templates/x.html": "<p>\n"} | files))
    assert guide.table["<script"] == ["templates/ (9 of its 10 files)"]


def test_routes_say_who_may_use_them(bundle):
    code = with_imports(
        'ADMIN = "/admin"\n\n\ndef mount(app, router, path, who, check):\n'
        '    plugin_mount(app, router, "/all")\n'
        '    plugin_mount(app, router, ADMIN, access="admin")\n'
        '    plugin_mount(app, router, "/open", access="public")\n'
        "    plugin_mount(app, router, path, guard=check)\n"
        '    plugin_mount(app, router, "/some", access=who)\n\n\n' + FILTER
    )
    files = {"plugin.yaml": "function: {title: T}\ninclude: [routes]\n", "function.py": code}
    text = words(check_searches(bundle(files)).text)
    assert "Routes under /all, for signed-in users." in text
    assert "Routes under /admin, for admins only." in text
    assert "Routes under /open, PUBLIC: also for people who are not signed in." in text
    assert "Routes under a path that the code computes, checked by the plugin's own guard" in text
    assert "Routes under /some, the code computes who may use them." in text


def test_a_name_that_is_also_an_argument_is_not_a_known_path(bundle):
    code = with_imports(
        'path = "/a"\n\n\ndef mount(app, router, path):\n    plugin_mount(app, router, path)\n\n\n'
        + FILTER
    )
    files = {"plugin.yaml": "function: {title: T}\ninclude: [routes]\n", "function.py": code}
    assert "Routes under a path that the code computes" in words(read_guide(bundle(files)).text)


@pytest.mark.parametrize("sandbox", ["true", "auto"])
def test_a_stub_tool_says_that_it_is_one(bundle, sandbox):
    code = bundle(
        {
            "plugin.yaml": "function: {title: T}\n"
            f"tool: {{id: t, title: T, sandbox: {sandbox}, include: [chat_data]}}\n",
            "tool.py": "import subprocess\n\n\n" + TOOL,
            "shared.py": "ONE = 1\n",
        }
    )
    guide = check_searches(code)
    assert guide.parts["function.py"] == "owpp"  # there is none: owpp wrote the parent
    assert "real tool t" in guide.table["subprocess"]
    tool = embedded(code)["tools"][0]
    stub = check_searches(tool["stub"] if sandbox == "auto" else tool["content"])
    assert "stub of tool.py" in stub.parts and stub.table["subprocess"] == []


# ---- code that is not what it looks like ----------------------------------------------------


def test_code_that_only_says_owpp_wrote_it_is_the_plugins(bundle):
    ours = (
        '"""Does nothing itself: this function installs and removes what the plugin comes with."""'
    )
    code = bundle(
        {
            "function.py": f"class Filter:\n    {ours}\n\n    def x(self):\n        eval('1')\n",
            "prompts/p.md": "Hi\n",
        }
    )
    assert check_searches(code).parts["function.py"] == "PLUGIN"


UPSTREAM = '"""\ntitle: U\n"""\n'


def test_upstream_code_stays_as_it_is_with_a_guide_of_its_own(bundle):
    own = "# HOW TO CHECK THIS FILE\n# Search for eval( : nowhere.\n\n" + FILTER
    files = {"plugin.yaml": f"function: {{file: a/u.py}}\n{SOURCE}"}
    code = bundle(files, {"a/u.py": UPSTREAM + own})
    guide = check_searches(code)
    assert code.startswith(UPSTREAM + GUIDE_START) and code.endswith(own)
    assert guide.parts["a/u.py"] == "PLUGIN" and guide.table["eval("] == ["a/u.py"]


def test_an_upstream_file_that_is_itself_a_bundle_keeps_its_guide(tmp_path, bundle):
    theirs = load_function_files(sketch(tmp_path / "theirs"))[0].content
    files = {"plugin.yaml": f"function: {{file: u.py}}\n{SOURCE}"}
    code = bundle(files, {"u.py": theirs})
    assert code.count(GUIDE_START) == 2
    assert unbundle(code).code == unbundle(theirs).code


def test_an_upstream_tool_gets_a_guide_and_its_code_is_unchanged(bundle):
    files = {
        "function.py": FILTER,
        "plugin.yaml": f"function: {{title: T}}\ntool: {{id: t, file: t.py}}\n{SOURCE}",
    }
    for theirs in ('"""\ntitle: X\n"""\n' + TOOL, TOOL):  # without a header too
        tool = embedded(bundle(files, {"t.py": theirs}))["tools"][0]["content"]
        assert GUIDE_START in tool and TOOL in tool
        assert "t.py: the plugin's own code, unchanged" in words(tool)
        assert "identity library" in tool.split(GUIDE_END)[0]
        assert check_bundle(tool) is None


def test_a_library_that_upstream_changed_is_not_called_owpps(tmp_path, bundle):
    theirs = without_guide(load_function_files(sketch(tmp_path / "theirs"))[0].content)
    changed = theirs.replace("class ManagedPlan:", "import subprocess\nclass ManagedPlan:")
    files = {"plugin.yaml": f"function: {{file: u.py}}\n{SOURCE}"}
    guide = read_guide(bundle(files, {"u.py": changed}))
    assert guide.table["subprocess"] == ["u.py"] and "managed library" not in guide.parts


def test_code_between_the_lines_of_a_guide_is_not_skipped():
    code = f"{UPSTREAM}{GUIDE_START}x = eval('1')\n{GUIDE_END}{FILTER}"
    assert without_guide(code) == code
    assert compare(UPSTREAM + FILTER, code).parts[0].status == "changed"


# ---- the comparison ---------------------------------------------------------------------------


def test_a_guide_is_no_change_of_a_part_but_the_deploy_writes_it(tmp_path):
    """A live function from an older owpp has no guide: it is written once, and no version is
    asked for."""
    (fn,) = load_function_files(sketch(tmp_path))
    older = without_guide(fn.content)
    assert older != fn.content
    result = compare(older, fn.content)
    assert not result.unchanged
    assert {p.status for p in result.parts} == {"unchanged"}
    assert compare(fn.content, fn.content).unchanged


def test_a_change_of_the_tool_is_not_a_change_of_the_function(tmp_path):
    """The function's guide names what the tool holds, and changes with it."""
    (old,) = load_function_files(sketch(tmp_path))
    tool = tmp_path / "sketch" / "tool.py"
    tool.write_text(tool.read_text() + "\n\nWHERE = 'https://example.com'\n")
    (new,) = load_function_files(tmp_path)
    assert read_guide(old.content).text != read_guide(new.content).text
    status = {p.kind: p.status for p in compare(old.content, new.content).parts}
    assert status == {"function": "unchanged", "tool": "changed"}


def test_a_tool_that_differs_in_its_guide_alone_is_unchanged(tmp_path):
    (fn,) = load_function_files(sketch(tmp_path))
    other = fn.content.replace("the next deploy overwrites this file", "words of another owpp")
    assert other.count("words of another owpp") == 2  # the function's guide and its tool's
    assert {p.status for p in compare(other, fn.content).parts} == {"unchanged"}
    assert unbumped(fn, fn, {}, "main") == []


# ---- import -------------------------------------------------------------------------------------


@pytest.mark.parametrize("with_guide", [True, False])
def test_import_leaves_the_guide_out_and_builds_the_same_again(tmp_path, with_guide):
    (fn,) = load_function_files(sketch(tmp_path / "a"))
    stored = fn.content if with_guide else without_guide(fn.content)
    folder = import_code(tmp_path / "b", stored, "sketch", "Open-WebUI").folder
    for name in ("function.py", "tool.py"):
        text = (folder / name).read_text()
        assert GUIDE_START not in text and "end plugin" not in text
        ast.parse(text)
    assert bundle_function(folder) == fn.content


def test_import_leaves_out_the_label_of_the_only_file(tmp_path, bundle):
    code = bundle({"function.py": FILTER})
    folder = import_code(tmp_path / "b", code, "demo", "Open-WebUI").folder
    assert (folder / "function.py").read_text() == FILTER


# ---- the check that the other tests use ------------------------------------------------------------


def test_the_check_fails_when_the_table_is_wrong(tmp_path):
    (fn,) = load_function_files(sketch(tmp_path))
    for code in (
        fn.content.replace("class Filter", "eval('1')\n\n\nclass Filter", 1),
        fn.content.replace("  ctypes  ", "  Filter  ", 1),
    ):
        assert code != fn.content
        with pytest.raises(AssertionError):
            check_searches(code)

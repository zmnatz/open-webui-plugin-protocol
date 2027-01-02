"""Shared helpers: plugin folders on disk, an Open-WebUI in memory, fake git repositories."""

from __future__ import annotations

import contextlib
import json
import re
import sys
import types
from dataclasses import dataclass
from pathlib import Path

import pytest
from fake_open_webui import FakeOpenWebUI, serve

from owpp.bundle import FunctionFile, bundle_function, load_function_files
from owpp.embedding import RESOURCE_KINDS, runtime_data, runtime_start
from owpp.flatten import strip_relative_imports
from owpp.layout import GUIDE_END, fill, split_guide, without_guide
from owpp.openwebui import MANAGED_BY
from owpp.sources import SHA40, Sources
from owpp.unbundle import unbundle

ROOT = Path(__file__).resolve().parent.parent

FILTER = '''"""
title: Demo Filter
author: me
description: A demo filter.
"""
class Filter:
    pass
'''

# A plugin with the least in it, for a test that is about something else.
FN = "function:\n  title: T\n"
EVENT = "class Event:\n    pass\n"
TOOLS = "class Tools:\n    pass\n"

SKILL_MD = "---\nname: s\n---\nbody\n"


INTEGRATION = ROOT / "tests" / "integration"
EXAMPLES = ROOT / "examples" / "plugins"


def pytest_addoption(parser):
    parser.addoption(
        "--examples", help="in tests/integration, check only these examples (ids, with spaces)"
    )


def examples_of(item) -> set[str]:
    """The examples that the test's parameters name, by id or by a path in their folder."""
    found = set()
    for value in item.callspec.params.values() if hasattr(item, "callspec") else ():
        if isinstance(value, Path) and value.is_relative_to(EXAMPLES):
            found.add(value.relative_to(EXAMPLES).parts[0])
        elif isinstance(value, str) and (EXAMPLES / value / "plugin.yaml").is_file():
            found.add(value)
    return found


def pytest_collection_modifyitems(config, items):
    """With `--examples "a b"`, a check of tests/integration that runs one time for each example
    runs only for those. CI passes the examples that a change touches (tools/affected_tests.py).
    A check that is not about one example, such as those of examples/gitops, always runs."""
    if config.getoption("--examples") is None:
        return
    wanted = set(config.getoption("--examples").split())
    of = {i: examples_of(i) if i.path.is_relative_to(INTEGRATION) else set() for i in items}
    config.hook.pytest_deselected(items=[i for i in items if of[i] and not of[i] & wanted])
    items[:] = [i for i in items if not of[i] or of[i] & wanted]


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    """A served fake Open-WebUI is on localhost; never send those requests through a proxy."""
    for name in (
        "http_proxy",
        "https_proxy",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "all_proxy",
        "ALL_PROXY",
    ):
        monkeypatch.delenv(name, raising=False)


def write_tree(root: Path, files: dict[str, str | bytes]) -> Path:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return root


CODE_FILES = ("function.py", "tool.py", "shared.py")


def with_imports(code: str) -> str:
    """`code` with the `from owpp.lib import ...` a plugin writes for the library names it uses,
    for fixtures written to exercise the libraries rather than the imports."""
    from owpp.imports import add_lib_imports

    return add_lib_imports(code)


def write_plugin(root: Path, files: dict[str, str | bytes]) -> Path:
    """write_tree, with each plugin source file given its library imports (with_imports)."""
    return write_tree(
        root,
        {
            name: with_imports(content)
            if name in CODE_FILES and isinstance(content, str)
            else content
            for name, content in files.items()
        },
    )


SKETCH = {
    "sketch/plugin.yaml": 'protocol: "0.10"\n'
    "function: {title: Sketch, description: A small plugin with every part., global: true}\n"
    "tool: {id: sketch, title: Sketch, include: [chat_data], access: public}\n"
    "include: [routes, chat_data]\n",
    "sketch/function.py": "from owpp.lib import plugin_config, plugin_template_text\n\n"
    "from shared import greeting\n\n"
    'PAGE = plugin_template_text("page.html")\n\n\n'
    "class Filter:\n"
    "    async def inlet(self, body: dict) -> dict:\n"
    '        body["greeting"] = greeting(plugin_config()["greeting"])\n'
    "        return body\n",
    "sketch/tool.py": "from shared import greeting\n\n\n"
    "class Tools:\n"
    "    async def hello(self) -> str:\n"
    '        """Say hello."""\n'
    '        return greeting("hello")\n',
    "sketch/shared.py": "def greeting(word: str) -> str:\n    return word.title()\n",
    "sketch/templates/page.html": "<p>__GREETING__</p>\n",
    "sketch/config.yaml": "greeting: ${SKETCH_GREETING:-hi}\n",
}


def sketch(root: Path) -> Path:
    """A small plugin with each part a bundle can have: a global filter and its tool, shared.py,
    libraries, a template and a config. Unit tests use it instead of an example, so that
    changing an example never changes owpp's tests. Returns the plugins folder."""
    return write_tree(root, SKETCH)


def embedded(code: str) -> dict:
    """The data of the runtime a bundle must have."""
    assert runtime_start(code) >= 0, "no runtime in the bundle"
    return runtime_data(code)


def above_runtime(code: str) -> str:
    """A bundle's code before its runtime (a tool's code is also in the runtime's data)."""
    assert runtime_start(code) >= 0, "no runtime in the bundle"
    return code[: runtime_start(code)]


def fake_fetcher(overrides: dict[str, str] | None = None):
    """A git that holds a stand-in for every file asked for, so no test needs the network:
    a SKILL.md and a reference under a folder, else a skill or a tool by the extension.
    `overrides` holds the content of some paths instead ({path in the repo: text})."""

    def fetcher(git: str, ref: str, paths: list[str]) -> dict:
        out: dict = {}
        for path in paths:
            if path.endswith("/"):
                out[f"{path}SKILL.md"] = SKILL_MD
                out[f"{path}references/a.md"] = "ref\n"
            elif overrides and path in overrides:
                out[path] = overrides[path]
            else:
                out[path] = (
                    SKILL_MD
                    if path.endswith(".md")
                    else "class Tools:\n    pass\n\nclass Event:\n    pass\n"
                )
        return out

    return fetcher


def fake_sources(overrides: dict[str, str] | None = None) -> Sources:
    """Sources over fake_fetcher."""
    return Sources(fake_fetcher(overrides))


class FakeRepo:
    """A git repository held in memory, so that the files, the commits and the branch-or-tag
    answers a test reads cannot disagree. `sources()` is a Sources that reads it.

    `files` ({path in the repository: content}) are what the commit `sha` holds; `commits`
    ({sha: files}) holds more than one. `branches` and `tags` are {name: sha}, and `head` is the
    default branch's commit. Another URL, or a name it does not have, is not found.

    `fetched`, `looked_up` and `kinds_asked` record what was asked."""

    def __init__(
        self,
        url: str,
        files: dict | None = None,
        *,
        sha: str = "a" * 40,
        commits: dict[str, dict] | None = None,
        branches: dict[str, str] | None = None,
        tags: dict[str, str] | None = None,
        head: str | None = None,
    ):
        self.url = url
        self.commits = commits if commits is not None else {sha: files or {}}
        self.branches = branches or {}
        self.tags = tags or {}
        self.head = head
        self.fetched: list[tuple[str, str, list[str]]] = []
        self.looked_up: list[tuple[str, str]] = []
        self.kinds_asked: list[tuple[str, str]] = []

    def fetch(self, git: str, sha: str, paths: list[str]) -> dict:
        self.fetched.append((git, sha, list(paths)))
        assert git == self.url, git
        files = self.commits[sha]
        out: dict = {}
        for path in paths:
            if path.endswith("/"):  # a folder; "./" is the whole repository
                base = "" if path == "./" else path
                out |= {k: v for k, v in files.items() if k.startswith(base)}
            elif path in files:
                out[path] = files[path]
        return out

    def lookup(self, git: str, ref: str) -> str | None:
        self.looked_up.append((git, ref))
        if SHA40.fullmatch(ref):  # a commit is itself
            return ref
        if git != self.url:
            return None
        if ref == "HEAD":
            return self.head
        if ref.startswith("refs/heads/"):
            return self.branches.get(ref.removeprefix("refs/heads/"))
        if ref.startswith("refs/tags/"):
            return self.tags.get(ref.removeprefix("refs/tags/"))
        return self.tags.get(ref) or self.branches.get(ref)  # a tag wins, as in git

    def kind(self, git: str, name: str) -> str | None:
        self.kinds_asked.append((git, name))
        if git != self.url:
            return None
        return "tag" if name in self.tags else "branch" if name in self.branches else None

    def sources(self) -> Sources:
        return Sources(self.fetch, self.lookup, self.kind)


@pytest.fixture
def functions_dir(tmp_path):
    """Make a plugins folder from {name: text}."""
    counter = iter(range(1000))

    def make(files: dict[str, str | bytes]) -> Path:
        return write_tree(tmp_path / f"fn{next(counter)}", files)

    return make


@pytest.fixture
def bundled(functions_dir):
    """Bundle one plugin, `viz`, from its plugin.yaml and its other files. Returns the function
    that a deploy sends. Each call is a plugin of its own."""

    def make(manifest: str, files: dict[str, str | bytes] | None = None) -> FunctionFile:
        files = {"plugin.yaml": manifest, **(files or {})}
        plugins = functions_dir({f"viz/{name}": text for name, text in files.items()})
        (function,) = load_function_files(plugins)
        return function

    return make


def running(folder: Path, files: dict[str, str | bytes], kind: str = "function") -> dict:
    """Write a plugin in `folder`, bundle it, and run the bundle as Open-WebUI loads a function or
    a tool: in a new module that is named after the folder. Returns the module's names."""
    write_plugin(folder, files)
    module = types.ModuleType(f"{kind}_{folder.name}_" + "0" * 32)
    sys.modules[module.__name__] = module  # pydantic resolves annotations through it
    try:
        exec(compile(bundle_function(folder), f"{folder.name}.py", "exec"), module.__dict__)
    finally:
        sys.modules.pop(module.__name__, None)
    return module.__dict__


def tool_code(function: FunctionFile) -> str:
    """The code of the first tool that the function installs."""
    return embedded(function.content)["tools"][0]["content"]


@pytest.fixture
def git_fn(functions_dir):
    """A live function this deploy already manages."""

    def make(fn_id: str, content: str, **extra) -> dict:
        (file,) = load_function_files(functions_dir({f"{fn_id}.py": content}))
        return {
            "id": fn_id,
            "name": file.name,
            "content": content,
            "meta": {"description": file.meta.description, "managed_by": MANAGED_BY},
            "type": "filter",
            "is_active": True,
            "is_global": False,
            **extra,
        }

    return make


@pytest.fixture
def stand_ins(monkeypatch):
    """Put modules in the place of Open-WebUI's until the test ends:
    `stand_ins({"open_webui.models.functions": {"Functions": Functions}})`. The packages above
    each one are stand-ins too."""

    def make(modules: dict[str, dict]) -> None:
        names = {
            ".".join(name.split(".")[:depth])
            for name in modules
            for depth in range(1, name.count(".") + 2)
        }
        for name in names:
            module = types.ModuleType(name)
            module.__dict__.update(modules.get(name, {}))
            monkeypatch.setitem(sys.modules, name, module)

    return make


def run_code(code: str, module: str = "demo") -> dict:
    """Run a bundle's or a tool's code, and return its names."""
    names: dict = {"__name__": module}
    exec(compile(code, f"{module}.py", "exec"), names)
    return names


LIBRARIES = ROOT / "src" / "owpp" / "runtime" / "lib"


def library(*names: str, module="function_demo_" + "0" * 32, **data) -> types.ModuleType:
    """Built-in libraries without a plugin around them, one below the other, as the bundler puts
    them in a bundle. `data` fills their placeholders: `CONFIG={"a": 1}` is `__CONFIG_DATA__`."""
    text = "\n".join(
        strip_relative_imports((LIBRARIES / f"{name}.py").read_text(), f"{name}.py")
        for name in names
    )
    for name, value in data.items():
        text = fill(text, f"__{name}_DATA__", json.dumps(json.dumps(value)))
    loaded = types.ModuleType(module)
    exec(compile(text, f"{names[-1]}.py", "exec"), loaded.__dict__)
    return loaded


# ---- the real Open-WebUI, behind the Fetch port (real_open_webui.py) --------------------


@pytest.fixture
def real_open_webui():
    """Make a RealOpenWebUI: the test harness, as deploy and import are given an Open-WebUI.
    One for each test."""
    from real_open_webui import RealOpenWebUI

    from owpp.testing import Harness

    with contextlib.ExitStack() as stack:

        def make(**kwargs) -> RealOpenWebUI:
            return RealOpenWebUI(stack.enter_context(Harness()), **kwargs)

        yield make


# ---- an Open-WebUI in memory (fake_open_webui.py) --------------------------------------


@pytest.fixture
def open_webui():
    """Make a FakeOpenWebUI; `.serve()` on the made one puts it behind a real HTTP server, until
    the test ends, and gives its URL."""
    with contextlib.ExitStack() as stack:

        def make(**kwargs) -> FakeOpenWebUI:
            fake = FakeOpenWebUI(**kwargs)
            fake.serve = lambda: stack.enter_context(serve(fake))
            return fake

        yield make


# ---- the guide at the top of a bundle (owpp.guide) ----------------------------------------

_LITERAL = re.compile(r'(?<=_json\.loads\()"(?:[^"\\\n]|\\.)*"(?=\))')


@dataclass
class Guide:
    """A bundle's guide as a reader takes it: its text, whose code each part is, and the places
    the search table gives for each text (none for one that is found nowhere)."""

    text: str
    parts: dict[str, str]
    table: dict[str, list[str]]


def read_guide(code: str) -> Guide:
    header, text, _ = split_guide(code)
    assert header and text, "no guide below the header"
    assert all(line.startswith("#") for line in text.splitlines())
    listed = re.findall(r"^# +\d+\. (owpp|PLUGIN) +([^:\n]+)", text, re.M)
    parts = {name: whose for whose, name in listed}
    table: dict[str, list[str]] = {}
    found = text.split("Found only in\n")[1].split("#\n#   Found nowhere:")[0]
    for line in found.splitlines():
        searched, places = re.fullmatch(r"#   (\S*) +(\S.*)", line).groups()
        if searched:
            row = table.setdefault(searched, [])
        row += [p.strip() for p in places.split(",") if p.strip()]
    if "Found nowhere:" in text:
        nowhere = text.split("Found nowhere:\n")[1].split("\n#\n")[0].split(GUIDE_END)[0]
        table |= {searched: [] for searched in nowhere.replace("#", " ").split()}
    return Guide(text, parts, table)


def check_searches(code: str) -> Guide:
    """Repeat each search of a bundle's guide, as a reader would, and fail when its table is not
    what the searches find. The parts are found by the texts the guide gives for them."""
    guide = read_guide(code)
    header, _, below = split_guide(code)
    low = below.lower()
    spans: dict[str, tuple[int, int]] = {}
    at = 0
    jumps = re.findall(
        r"^# +\d+\. \w+ +([^:\n]+)(?:(?!^# +\d+\. )[\s\S])*?^# +(starts|ends) at: +(.+)$",
        guide.text,
        re.M,
    )
    assert [name for name, *_ in jumps] == list(guide.parts)
    for i, (name, how, text) in enumerate(jumps):
        hit = low.find(text.lower())
        assert hit >= at, f"the first hit of {text!r} is not in {name}"
        if how == "ends":
            spans[name] = (at, at := below.index("\n", hit) + 1)
        else:
            following = jumps[i + 1][2].lower() if i + 1 < len(jumps) else None
            end = below.rindex("\n", 0, low.find(following)) if following else len(below)
            spans[name] = (at, at := end)
    places = {name: _LITERAL.sub('""', below[a:b]) for name, (a, b) in spans.items()}
    places["docstring header"] = header
    own = unbundle(code)
    for kind in RESOURCE_KINDS:
        for item in getattr(own, kind):
            plain = {k: without_guide(v) if isinstance(v, str) else v for k, v in item.items()}
            places[f"{kind[:-1]} {item['id']}"] = json.dumps(plain, ensure_ascii=False)
    for library, data in own.data.items():
        if library == "tool_calls":
            places[f"real tool {data['tool']}"] = data["code"]
        elif library == "config":
            places["config.yaml"] = json.dumps(data, ensure_ascii=False)
        elif library in ("static", "templates", "assets"):
            if library == "static":
                places["static library"] += json.dumps(data | {"files": {}}, ensure_ascii=False)
            for path, file in (data if library == "templates" else data["files"]).items():
                places[f"{library}/{path}"] = json.dumps({path: file}, ensure_ascii=False)
    assert len(guide.table) > 20
    for text, listed in guide.table.items():
        found = {name for name, inside in places.items() if text.lower() in inside.lower()}
        for many in [p for p in listed if p.endswith(" files)")]:
            folder, count = re.fullmatch(r"(\w+/) \((\d+) of its \d+ files\)", many).groups()
            inside = {name for name in found if name.startswith(folder)}
            assert len(inside) == int(count), text
            found = found - inside | {many}
        assert found == set(listed), f"{text!r} is in {sorted(found)}, not in {listed}"
        # The search itself, on the text as it is: nothing the names above do not account for.
        assert (text.lower() in (header + below).lower()) == bool(listed), text
    return guide

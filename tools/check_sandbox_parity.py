"""Compare owpp.sandbox with Open-WebUI's own tool sandbox loader, to find drift.

    uv run python tools/check_sandbox_parity.py /path/to/open-webui

`owpp.sandbox.sandbox_problem` is a port of `load_sandboxed_tool` (backend/open_webui/utils/
tool_sandbox.py in Open-WebUI's development branch; open_webui/utils/ in a release wheel). This script loads that file unchanged, with
only the modules it imports stubbed, and runs both on the tools of tests/test_sandbox.py, the
tools of the example plugins and some edge cases. It also compares the `pydantic-monty` that
Open-WebUI pins with the one owpp runs. It prints each difference and exits 1 when there is one.
A `def` method is expected to differ: `owpp check` has its own finding for it.
"""

from __future__ import annotations

import asyncio
import importlib.metadata
import importlib.util
import json
import logging
import re
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

import test_sandbox  # noqa: E402

from owpp.bundle import load_function_files  # noqa: E402
from owpp.check import bundle_parts  # noqa: E402
from owpp.sandbox import sandbox_problem  # noqa: E402
from owpp.sources import Sources  # noqa: E402

EXPECTED = {"a def method"}  # owpp's async def finding owns it

EDGE_CASES = {
    "a guarded import": "try:\n    import logging\nexcept ImportError:\n    logging = None\n\n"
    + test_sandbox.tool("    async def go(self):\n        import uuid\n        return 1\n"),
    "http_request and print": "HTTP = http_request\nprint('x')\n\n"
    + test_sandbox.tool("    async def go(self):\n        return 1\n"),
    "a def method": test_sandbox.tool("    def go(self):\n        return 1\n"),
    "required valves, ellipsis and factories": (
        "from pydantic import BaseModel, Field\nclass Tools:\n    class Valves(BaseModel):\n"
        "        A: str = Field(...)\n        B: str = Field(default=...)\n"
        "        C: dict = Field(default_factory=dict)\n        D: set = Field(default_factory=set)\n"
        "    def __init__(self):\n        self.valves = self.Valves()\n        x = self.valves.C\n"
    ),
    "a required valve that __init__ reads": (
        "from pydantic import BaseModel\nclass Tools:\n    class Valves(BaseModel):\n        A: str\n"
        "    def __init__(self):\n        self.valves = self.Valves()\n        x = self.valves.A\n"
    ),
    "a lambda as default_factory": (
        "from pydantic import BaseModel, Field\nclass Tools:\n    class Valves(BaseModel):\n"
        "        A: list = Field(default_factory=lambda: [])\n"
    ),
    "odd annotations": (
        "from typing import Optional, Literal\nclass Tools:\n"
        "    async def go(self, a: Optional[str] = None, b: Literal['x', 'y'] = 'x', c: 'Foo' = None, "
        "d: dict[str, int] = {}, e: list[int] | None = None, *args, f: int = 1, **kw):\n        pass\n"
    ),
    "a positional-only argument": "class Tools:\n    async def go(self, a, /, b=LIMIT):\n        pass\n",
    "user valves read in __init__": (
        "from pydantic import BaseModel\nclass Tools:\n    class UserValves(BaseModel):\n        U: int = 2\n"
        "    def __init__(self):\n        self.u = self.UserValves().U\n"
    ),
    "citation and file_handler": (
        "class Tools:\n    def __init__(self):\n        self.citation = True\n        self.file_handler = True\n"
    ),
    "an empty requirements": '"""\ntitle: x\nrequirements:\n"""\nclass Tools:\n    pass\n',
    "a header after a blank line": '\n"""\nrequirements: x\n"""\nclass Tools:\n    pass\n',
    "from __future__": "from __future__ import annotations\nclass Tools:\n    pass\n",
    "a pydantic import in a try": (
        "try:\n    from pydantic import BaseModel\nexcept ImportError:\n    pass\nclass Tools:\n    pass\n"
    ),
}


def _utils_dir(checkout: Path):
    """The utils dir, in either layout: a dev checkout (backend/open_webui/utils) or the wheel
    (open_webui/utils)."""
    for candidate in (
        checkout / "backend" / "open_webui" / "utils",
        checkout / "open_webui" / "utils",
    ):
        if (candidate / "tool_sandbox.py").is_file():
            return candidate
    raise SystemExit(
        f"no utils/ with tool_sandbox.py in {checkout} (a dev checkout or a release wheel)"
    )


def stub_open_webui(checkout: Path):
    """Load the loader with the Open-WebUI modules it imports stubbed. `extract_frontmatter` is
    Open-WebUI's own function, cut out of utils/plugin.py."""

    def module(name, **attrs):
        stub = types.ModuleType(name)
        stub.__dict__.update(attrs)
        sys.modules[name] = stub

    for name in ("", ".models", ".retrieval", ".retrieval.web", ".utils"):
        module(f"open_webui{name}")
    module(
        "open_webui.env",
        AIOHTTP_CLIENT_ALLOW_REDIRECTS=True,
        AIOHTTP_CLIENT_SESSION_SSL=None,
        AIOHTTP_CLIENT_TIMEOUT_TOOL_SERVER=10,
    )
    module("open_webui.models.config", Config=object)
    module(
        "open_webui.retrieval.web.utils",
        assert_identity_encoding=None,
        get_ssrf_safe_session=None,
        get_text_encoding=None,
        validate_url=None,
    )
    module(
        "open_webui.utils.json_codec",
        JSONCodec=types.SimpleNamespace(
            loads=json.loads, dumps=lambda value, default=None: json.dumps(value, default=default)
        ),
    )
    backend = _utils_dir(checkout)
    source = (backend / "plugin.py").read_text()
    start = source.index("def extract_frontmatter")
    namespace = {"re": re, "log": logging.getLogger("plugin")}
    exec(source[start : source.index("\ndef ", start + 10)], namespace)
    module("open_webui.utils.plugin", extract_frontmatter=namespace["extract_frontmatter"])
    spec = importlib.util.spec_from_file_location("tool_sandbox", backend / "tool_sandbox.py")
    loader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loader)
    return loader


def cases() -> dict[str, str]:
    found = {"CLEAN": test_sandbox.CLEAN}
    found |= {name: code for name, (code, _problem) in test_sandbox.REFUSED.items()}
    found |= EDGE_CASES
    with Sources() as sources:
        for fn in load_function_files(ROOT / "examples" / "plugins", sources):
            for part, code in bundle_parts(fn)[1:]:
                found[f"example {fn.id}: {part}"] = code
    with tempfile.TemporaryDirectory() as folder:
        plugin = Path(folder) / "mini"
        plugin.mkdir()
        (plugin / "plugin.yaml").write_text(
            'protocol: "0.7"\nfunction: {title: Mini, global: true}\ntool: {id: mini, title: Mini}\n'
        )
        (plugin / "function.py").write_text(
            "class Filter:\n    async def inlet(self, body):\n        return body\n"
        )
        (plugin / "tool.py").write_text(
            'class Tools:\n    async def hello(self) -> str:\n        """Hi."""\n        return "hi"\n'
        )
        with Sources() as sources:
            for fn in load_function_files(Path(folder), sources):
                found["a tool with only the runtime"] = bundle_parts(fn)[1][1]
    return found


def monty_difference(checkout: Path) -> str | None:
    """How the `pydantic-monty` of Open-WebUI (backend/requirements.txt) and of owpp differ."""
    found = re.search(
        r"^pydantic-monty==(\S+)", (checkout / "backend" / "requirements.txt").read_text(), re.M
    )
    theirs = found.group(1) if found else None
    ours = importlib.metadata.version("pydantic-monty")
    if theirs == ours:
        return None
    return f"DIFFERS: pydantic-monty\n  open-webui: {theirs}\n  owpp:       {ours}"


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    checkout = Path(sys.argv[1])
    loader = stub_open_webui(checkout)

    def upstream(code: str) -> str | None:
        try:
            asyncio.run(loader.load_sandboxed_tool("tool", code))
        except Exception as error:
            return str(getattr(error, "detail", None) or error)
        return None

    monty = monty_difference(checkout)
    if monty:
        print(monty)
    differing = int(bool(monty))
    for name, code in cases().items():
        theirs, ours = upstream(code), sandbox_problem(code)
        if theirs == ours:
            continue
        expected = name in EXPECTED
        differing += not expected
        print(
            f"{'expected' if expected else 'DIFFERS'}: {name}\n  open-webui: {theirs}\n  owpp:       {ours}"
        )
    print(f"{differing} difference(s)")
    return 1 if differing else 0


if __name__ == "__main__":
    sys.exit(main())

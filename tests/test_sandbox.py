"""Whether a tool loads in Open-WebUI's tool sandbox (owpp.sandbox), on the real Monty.

Open-WebUI loads a tool there with `load_sandboxed_tool` (backend/open_webui/utils/tool_sandbox.py)
when `ENABLE_TOOL_SANDBOX=true`. Each case here is a tool that the real Monty loads or refuses."""

from __future__ import annotations

import pytest

from owpp.sandbox import sandbox_problem

CLEAN = (
    "from typing import Optional\nimport json\nfrom pydantic import BaseModel, Field\n\n\n"
    "class Tools:\n"
    "    class Valves(BaseModel):\n"
    "        LIMIT: int = Field(default=3, description='n')\n"
    "        TAGS: list = Field(default_factory=list)\n"
    "        NAME: str\n\n"
    "    class UserValves(BaseModel):\n"
    "        MINE: bool = False\n\n"
    "    def __init__(self):\n"
    "        self.valves = self.Valves()\n"
    "        self.limit = self.valves.LIMIT\n\n"
    "    async def go(self, x: str = 'a', n: int = -1, y: Optional[str] = None, "
    "z: str = Field(default='q')):\n"
    '        """Go."""\n'
    "        return json.dumps([x, n, y, self.valves.TAGS])\n"
)


def tool(body: str, head: str = "") -> str:
    return f"{head}class Tools:\n{body}"


def test_a_tool_the_sandbox_loads_has_no_problem():
    assert sandbox_problem(CLEAN) is None


@pytest.mark.parametrize(
    ("code", "problem"),
    [
        pytest.param(
            '"""\ntitle: T\nrequirements: requests\n"""\n\nclass Tools:\n    pass\n',
            "The tool sandbox cannot install packages; remove `requirements` from the frontmatter.",
            id="requirements",
        ),
        pytest.param(
            "import uuid\n\nclass Tools:\n    pass\n",
            "ModuleNotFoundError: No module named 'uuid'",
            id="a module Monty lacks",
        ),
        pytest.param(
            "from urllib.parse import quote\n\nclass Tools:\n    pass\n",
            "ModuleNotFoundError: No module named 'urllib'",
            id="a package of a module Monty lacks",
        ),
        pytest.param(
            "import collections.abc\n\nclass Tools:\n    pass\n",
            "ModuleNotFoundError: No module named 'collections.abc'; 'collections' is not a package",
            id="a submodule",
        ),
        pytest.param(
            "class Failure(RuntimeError):\n    pass\n\nclass Tools:\n    pass\n",
            "NotImplementedError: The monty syntax parser does not yet support class inheritance and metaclasses",
            id="inheritance",
        ),
        pytest.param(
            tool("    class Config:\n        a = 1\n"),
            "NotImplementedError: The monty syntax parser does not yet support class bodies "
            "containing anything other than methods and simple class variables",
            id="a nested class",
        ),
        pytest.param(
            tool("    @staticmethod\n    async def h():\n        return 1\n"),
            "NotImplementedError: The monty syntax parser does not yet support method decorators "
            "(classmethod/staticmethod/property)",
            id="a method decorator",
        ),
        pytest.param(
            tool("    async def go(self):\n        'x'\n\nTools.go.__doc__ = 'y'\n"),
            "AttributeError: 'function' object has no attribute '__doc__' and no __dict__ for setting new attributes",
            id="__doc__",
        ),
        pytest.param(
            "import os\n\nclass Tools:\n    class Valves:\n        N: str = os.getenv('X')\n",
            "Valves.N needs a literal value in the tool sandbox, not `os.getenv('X')`",
            id="a valve default that is not a literal",
        ),
        pytest.param(
            tool("    async def go(self, a: str = LIMIT):\n        pass\n"),
            "go(a) needs a literal value in the tool sandbox, not `LIMIT`",
            id="a method default that is not a literal",
        ),
        pytest.param(
            tool("    def __init__(self):\n        import uuid\n"),
            "ModuleNotFoundError: No module named 'uuid'",
            id="an __init__ that fails",
        ),
        pytest.param(
            "class Helper:\n    pass\n",
            "No Tools class found in the module",
            id="no Tools class",
        ),
    ],
)
def test_a_tool_the_sandbox_refuses_gives_its_reason(code, problem):
    assert sandbox_problem(code) == problem


def test_a_guarded_import_and_an_import_in_a_method_are_fine():
    code = "try:\n    import logging\nexcept ImportError:\n    logging = None\n\n" + tool(
        "    async def go(self):\n        import uuid\n        return 1\n"
    )
    assert sandbox_problem(code) is None


def test_a_tool_may_name_http_request_and_print_while_it_loads(capsys):
    code = "HTTP = http_request\nprint('loading')\n\n" + tool(
        "    async def go(self):\n        return 1\n"
    )
    assert sandbox_problem(code) is None
    assert capsys.readouterr().out == ""


def test_a_header_that_is_not_on_the_first_line_is_not_read():
    code = '\n"""\nrequirements: requests\n"""\n\nclass Tools:\n    pass\n'
    assert sandbox_problem(code) is None


def test_a_from_future_import_is_refused_because_the_sandbox_puts_code_before_it():
    code = "from __future__ import annotations\n\nclass Tools:\n    pass\n"
    assert (
        sandbox_problem(code) == "from __future__ imports must occur at the beginning of the file"
    )


def test_a_method_written_as_def_is_left_to_the_async_def_check():
    assert sandbox_problem(tool("    def go(self):\n        return 1\n")) is None


def test_code_that_does_not_compile_is_left_to_the_compile_check():
    assert sandbox_problem("def f(:\n") is None

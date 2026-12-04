"""The stub tool of a `sandbox: true` tool (docs/plugin-format.md#tool).

Open-WebUI's tool sandbox runs a tool in Monty, which cannot reach the server. So the tool it
installs is a stub written from tool.py: the same methods, parameters, docstrings and valves, and
each method only answers that its call is recorded. The function makes the call with the real
tool.py (the tool_calls library). The stub keeps from tool.py only what Monty can run: its imports
of `typing` and `pydantic`, and the Tools class's methods and Valves classes.
"""

from __future__ import annotations

import ast
import builtins

from .errors import OwppError

# The modules a stub keeps its imports of: what its annotations and valves can use.
KEPT_IMPORTS = ("__future__", "typing", "pydantic")
VALVES = ("Valves", "UserValves")


def recorded_answer(tool_id: str) -> dict:
    """What each method of the stub answers (the tool_calls library's plugin_tool_recorded_answer).

    The note must match plugin_tool_calls.py's: a model reads a queue word such as "pending" as
    "not done yet", sends the call again, and a repeat makes the change twice."""
    return {
        "owpp_call": "recorded",
        "tool": tool_id,
        "note": (
            "The function makes this call before you read the result."
            " Do not make this call again: it is recorded."
            " A read asked before your changes shows the state before them."
        ),
    }


def _kept_import(node: ast.stmt) -> bool:
    if isinstance(node, ast.ImportFrom):
        return not node.level and (node.module or "").split(".")[0] in KEPT_IMPORTS
    if isinstance(node, ast.Import):
        return all(a.name.split(".")[0] in KEPT_IMPORTS for a in node.names)
    return False


def _imported(nodes: list[ast.stmt]) -> set[str]:
    names = set()
    for node in nodes:
        for alias in node.names:  # type: ignore[attr-defined]
            names.add((alias.asname or alias.name).split(".")[0])
    return names


def _method(node: ast.FunctionDef | ast.AsyncFunctionDef, answer: dict) -> ast.AsyncFunctionDef:
    """The stub of one method: async, its arguments without the `__name__` ones Open-WebUI fills
    in, its docstring, and a body that returns `answer`."""
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    kept = [(a, d) for a, d in zip(positional, defaults, strict=True) if not a.arg.startswith("__")]
    kwonly = [
        (a, d)
        for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True)
        if not a.arg.startswith("__")
    ]
    first_default = next((i for i, (_, d) in enumerate(kept) if d is not None), len(kept))
    body: list[ast.stmt] = []
    doc = ast.get_docstring(node, clean=False)
    if doc is not None:
        body.append(ast.Expr(ast.Constant(doc)))
    body.append(ast.Return(ast.parse(repr(answer), mode="eval").body))
    return ast.AsyncFunctionDef(
        name=node.name,
        args=ast.arguments(
            posonlyargs=[],
            args=[a for a, _ in kept],
            vararg=None,
            kwonlyargs=[a for a, _ in kwonly],
            kw_defaults=[d for _, d in kwonly],
            kwarg=None,
            defaults=[d for _, d in kept[first_default:]],
        ),
        body=body,
        decorator_list=[],
        returns=node.returns,
        type_params=[],
    )


def _check_names(file: str, nodes: list[ast.AST], known: set[str]) -> None:
    """Every name the stub's annotations, defaults and valves use must be in the stub: a builtin,
    or imported from a module it keeps."""
    for top in nodes:
        for node in ast.walk(top):
            if isinstance(node, ast.Name) and node.id not in known:
                raise OwppError(
                    f"{file}:{node.lineno}: `{node.id}` is not in the stub tool that `sandbox: "
                    "true` installs: it keeps only builtins and what tool.py imports from "
                    f"{', '.join(m for m in KEPT_IMPORTS if m != '__future__')}"
                )


def stub_tool(code: str, tool_id: str, file: str) -> str:
    """The stub of the tool `code` (tool.py, without its header), as Python source."""
    try:
        tree = ast.parse(code, filename=file)
    except SyntaxError as e:
        raise OwppError(f"{file}:{e.lineno}: {e.msg}") from e
    tools = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Tools"), None)
    if tools is None:
        raise OwppError(f"{file}: a tool needs a `class Tools`")
    # Once each: tool.py from `owpp import` holds shared.py's imports too.
    kept = {ast.unparse(n): n for n in tree.body if _kept_import(n)}
    imports = list(kept.values())
    answer = recorded_answer(tool_id)
    valves = [n for n in tools.body if isinstance(n, ast.ClassDef) and n.name in VALVES]
    methods = [
        _method(n, answer)
        for n in tools.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_")
    ]
    if not methods:
        raise OwppError(f"{file}: the Tools class has no method the model can call")
    future = [n for n in imports if isinstance(n, ast.ImportFrom) and n.module == "__future__"]
    known = set(dir(builtins)) | _imported([n for n in imports if n not in future])
    checked: list[ast.AST] = []
    for cls in valves:
        fields = [f for f in cls.body if isinstance(f, ast.AnnAssign)]
        checked += [
            *cls.bases,
            *(f.annotation for f in fields),
            *(f.value for f in fields if f.value),
        ]
    for method in methods:
        checked += [a.annotation for a in method.args.args + method.args.kwonlyargs if a.annotation]
        checked += [d for d in method.args.defaults + method.args.kw_defaults if d is not None]
        checked += [method.returns] if method.returns else []
    _check_names(file, checked, known | {cls.name for cls in valves})
    body: list[ast.stmt] = []
    doc = ast.get_docstring(tools, clean=False)
    if doc is not None:
        body.append(ast.Expr(ast.Constant(doc)))
    body += valves
    if any(cls.name == "Valves" for cls in valves):
        init = ast.parse("def __init__(self):\n    self.valves = self.Valves()\n").body[0]
        body.append(init)
    body += methods
    stub = ast.Module(
        body=[*imports, ast.ClassDef("Tools", [], [], body, [], type_params=[])],
        type_ignores=[],
    )
    return (
        "# The stub of tool.py that `sandbox: true` installs: each method answers that its call is\n"
        "# recorded, and the function makes the call (owpp's tool_calls library).\n\n"
        + ast.unparse(ast.fix_missing_locations(stub))
        + "\n"
    )

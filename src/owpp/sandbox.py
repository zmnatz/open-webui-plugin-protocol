"""Whether a tool loads in Open-WebUI's tool sandbox.

With `ENABLE_TOOL_SANDBOX=true`, Open-WebUI runs each workspace tool in Monty (pydantic-monty)
instead of in its own process. It loads a tool with `load_sandboxed_tool`
(backend/open_webui/utils/tool_sandbox.py), and a tool that Monty cannot run fails when it is
saved. `sandbox_problem` does that load on the same Monty (pinned in pyproject.toml as
Open-WebUI pins it), so what it says is what Open-WebUI says.

It is the load of `load_sandboxed_tool`, ported: that module is in Open-WebUI's development
branch and not in the release `owpp test` runs, and it imports Open-WebUI itself. The port keeps
what decides if a tool loads, and leaves out what builds the host-side tool: pydantic models, the
tool specs, and the call of a method. A method written as `def` is left out too, because
`owpp check` has its own finding for it (docs/commands/check.md#async-def).
"""

from __future__ import annotations

import ast
import asyncio
import re

from pydantic_monty import AsyncMonty, MontyError

VALVES = ("Valves", "UserValves")
FACTORIES = {"list": list, "dict": dict, "set": set}

# Valves cannot be pydantic models in Monty (no inheritance, no nested classes), so the source
# gets these instead. They read the values the host validated.
PRELUDE = """
class _Valves:
    def __init__(self, **values):
        self._values = {**__valves__, **values}
        for key, value in self._values.items():
            setattr(self, key, value)

    def model_dump(self):
        return dict(self._values)


class _UserValves:
    def __init__(self, **values):
        self._values = {**__user_valves__, **values}
        for key, value in self._values.items():
            setattr(self, key, value)

    def model_dump(self):
        return dict(self._values)

"""


def _requires_packages(code: str) -> bool:
    """`requirements:` with a value in the header, read as Open-WebUI's `extract_frontmatter`
    reads it: the header starts on the first line, with `\"\"\"` alone."""
    lines = code.splitlines()
    if not lines or lines[0].strip() != '"""':
        return False
    for line in lines[1:]:
        if '"""' in line:
            break
        match = re.match(r"^\s*([a-z_]+):\s*(.*)\s*$", line, re.IGNORECASE)
        if match and match.group(1).strip() == "requirements" and match.group(2).strip():
            return True
    return False


def _name(node: ast.expr) -> str | None:
    """`Field` for both `Field` and `pydantic.Field`."""
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else None


def _is_field(node: ast.expr) -> bool:
    return isinstance(node, ast.Call) and _name(node.func) == "Field"


def _literal(node: ast.expr, where: str):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError):
        raise ValueError(
            f"{where} needs a literal value in the tool sandbox, not `{ast.unparse(node)}`"
        ) from None


def _check_default(node: ast.expr, where: str) -> None:
    """A default is a literal, or `Field(...)` with literal arguments (`list`, `dict` or `set`
    as `default_factory`). The sandbox reads it from the source and never runs it."""
    if not _is_field(node):
        _literal(node, where)
        return
    for keyword in node.keywords:
        if keyword.arg == "default_factory" and _name(keyword.value) in FACTORIES:
            continue
        if keyword.arg:
            _literal(keyword.value, where)
    for arg in node.args:
        _literal(arg, where)


def _field_default(node: ast.Call) -> ast.expr | None:
    """The default of a `Field(...)`: its first argument or `default=`, else a call of its
    `default_factory`. None when it has none, or `...`: the valve is then required."""
    keywords = {keyword.arg: keyword.value for keyword in node.keywords}
    default = node.args[0] if node.args else keywords.get("default")
    if default is None and "default_factory" in keywords:
        return ast.Call(func=keywords["default_factory"], args=[], keywords=[])
    if isinstance(default, ast.Constant) and default.value is ...:
        return None
    return default


def _plain_default(node: ast.expr) -> ast.expr:
    """What Monty gets in place of a `Field(...)` default: the default itself."""
    if not _is_field(node):
        return node
    return _field_default(node) or ast.Constant(None)


def _defaults(cls: ast.ClassDef | None) -> dict:
    """The default of each valve that has one, as the host gives them to Monty. A valve without
    one is required, and the host gives Monty nothing for it."""
    found = {}
    for field in cls.body if cls else []:
        if not (isinstance(field, ast.AnnAssign) and isinstance(field.target, ast.Name)):
            continue
        if field.value is None:
            continue
        name = field.target.id
        if not _is_field(field.value):
            found[name] = ast.literal_eval(field.value)
            continue
        default = _field_default(field.value)
        if isinstance(default, ast.Call):  # a default_factory: _check_literals allows only these
            found[name] = FACTORIES[_name(default.func)]()
        elif default is not None:
            found[name] = ast.literal_eval(default)
    return found


def _check_literals(tools: ast.ClassDef, nested: dict[str, ast.ClassDef]) -> None:
    for cls in nested.values():
        for field in cls.body:
            if (
                isinstance(field, ast.AnnAssign)
                and isinstance(field.target, ast.Name)
                and field.value
            ):
                _check_default(field.value, f"{cls.name}.{field.target.id}")
    for method in tools.body:
        if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) or method.name[0] == "_":
            continue
        arguments = method.args
        positional = [*arguments.posonlyargs, *arguments.args]
        pairs = list(
            zip(
                positional[len(positional) - len(arguments.defaults) :],
                arguments.defaults,
                strict=True,
            )
        )
        pairs += list(zip(arguments.kwonlyargs, arguments.kw_defaults, strict=True))
        for argument, default in pairs:
            if default is not None:
                _check_default(default, f"{method.name}({argument.arg})")


def _source(tree: ast.Module, tools: ast.ClassDef, nested: dict[str, ast.ClassDef]) -> str:
    """The source Monty runs: no pydantic, no nested Valves classes, plain defaults."""
    tree.body = [
        n
        for n in tree.body
        if not (isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] == "pydantic")
        and not (
            isinstance(n, ast.Import) and all(a.name.split(".")[0] == "pydantic" for a in n.names)
        )
    ]
    tools.body = [n for n in tools.body if n not in nested.values()] or [ast.Pass()]
    for function in tools.body:
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function.args.defaults = [_plain_default(d) for d in function.args.defaults]
            function.args.kw_defaults = [d and _plain_default(d) for d in function.args.kw_defaults]
    source = PRELUDE + ast.unparse(ast.fix_missing_locations(tree)) + "\n"
    return source + "".join(f"Tools.{name} = _{name}\n" for name in nested)


async def _http_request(*args, **kwargs):
    """The sandbox's only way to the network. A load never calls it, and the check must not."""
    raise RuntimeError("owpp check does not send requests")


async def _load(source: str, valves: dict, user_valves: dict) -> None:
    async with (
        AsyncMonty() as pool,
        pool.checkout(limits={"max_feed_duration_secs": 10}) as session,
    ):
        await session.feed_run(
            source + "Tools()\n",
            inputs={"__valves__": valves, "__user_valves__": user_valves, "__arguments__": {}},
            external_lookup={"http_request": _http_request},
            print_callback=lambda _stream, _text: None,  # Open-WebUI logs it; here it is noise
        )


def sandbox_problem(code: str) -> str | None:
    """Why Open-WebUI's tool sandbox cannot load the tool `code`, or None when it can. It gives
    the first reason only: fix it and look again. Code that does not compile gets None, as
    `owpp check` reports that."""
    if _requires_packages(code):
        return (
            "The tool sandbox cannot install packages; remove `requirements` from the frontmatter."
        )
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    tools = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Tools"), None)
    if tools is None:
        return "No Tools class found in the module"
    nested = {n.name: n for n in tools.body if isinstance(n, ast.ClassDef) and n.name in VALVES}
    try:
        _check_literals(tools, nested)
        valves, user_valves = _defaults(nested.get("Valves")), _defaults(nested.get("UserValves"))
    except ValueError as error:
        return str(error)
    try:
        asyncio.run(_load(_source(tree, tools, nested), valves, user_valves))
    except MontyError as error:
        return str(error)
    return None

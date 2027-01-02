"""Turning a plugin's files, written as ordinary Python, into the one module Open-WebUI stores.

This module only reads source; owpp.imports writes imports into it (for create and migrate).

`function.py` and `tool.py` import what they use, including the plugin's own code
(`from shared import NAME`, or `from shared.board import NAME` when shared/ is a folder) and the
libraries (`from owpp.lib import NAME`). Those are real imports for an editor and for tests. In the
bundle, those files and the libraries are already above the file, so the bundler removes the lines
and the names are in scope. Removing one is only
safe for a top-level import without `as`, and only if the files do not define the same name,
since they become one namespace. Anything else is refused here, with the line it is on
(docs/adr/0002-plugin-source-is-python.md). The libraries import each other relatively
(`from .plugin_core import plugin_app`), and those imports go the same way.
"""

from __future__ import annotations

import ast
import builtins
import keyword
import re
import symtable
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from .errors import OwppError
from .layout import add_label, hoist_future
from .manifest import read_text

SHARED = "shared"
EVENTS = "events"
# The folders of the plugin's own code. Each file in one is a module that others can import.
PACKAGES = (SHARED, EVENTS)
LIB = "owpp.lib"
# function.py and tool.py are bundled into separate modules, so neither can import the other.
SEPARATE = ("function", "tool")
# `{{file:NAME}}`, replaced by the sibling file's text (deprecated: templates/ does it as Python).
FILE_TOKEN = re.compile(r"\{\{file:([A-Za-z0-9_.-]+)\}\}")
# What the compiler looks up for itself, which no source has to define: `__class__` for `super`,
# the others around annotations (Python 3.14 and later).
COMPILER_NAMES = {"__class__", "__classdict__", "__conditional_annotations__"}


def _top_level(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """The module's statements, including those inside a top-level if/try/with/for/while."""
    for node in body:
        yield node
        if isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
            for field in ("body", "orelse", "finalbody"):
                yield from _top_level(getattr(node, field, []))
            for handler in getattr(node, "handlers", []):
                yield from _top_level(handler.body)


def _targets(node: ast.expr) -> Iterator[ast.Name]:
    if isinstance(node, ast.Name):
        yield node
    elif isinstance(node, (ast.Tuple, ast.List)):
        for element in node.elts:
            yield from _targets(element)
    elif isinstance(node, ast.Starred):
        yield from _targets(node.value)


def defined(tree: ast.Module, imports: bool = True) -> dict[str, int]:
    """Names the module binds at its top level, with the line of the first binding. With
    `imports=False`, names bound by an import do not count."""
    names: dict[str, int] = {}
    for node in _top_level(tree.body):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.setdefault(node.name, node.lineno)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                for name in _targets(target):
                    names.setdefault(name.id, node.lineno)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and node.value is not None:
            for name in _targets(node.target):
                names.setdefault(name.id, node.lineno)
        elif imports and isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias.name != "*":
                    from_import = isinstance(node, ast.ImportFrom)
                    names.setdefault(bound_name(alias, from_import), node.lineno)
    return names


def bound_name(alias: ast.alias, from_import: bool) -> str:
    """The name an import alias binds: `as` name, else the name (`import a.b` binds `a`)."""
    if alias.asname:
        return alias.asname
    return alias.name if from_import else alias.name.split(".")[0]


def futures(tree: ast.Module) -> set[str]:
    """The features of the module's `from __future__` lines."""
    return {
        alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "__future__"
        for alias in node.names
    }


def bindings(tree: ast.Module) -> list[tuple[str, int, str | None]]:
    """Every binding of a module-level name, in order: (name, line, module) where module is
    what an import binds it from (None for any other binding). Covers assignments, defs and
    classes, imports, `for`/`with`/`except`/`match` targets, `:=`, and a `global` name that a
    function assigns."""
    out: list[tuple[str, int, str | None]] = []
    comprehensions = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)

    def walk(node: ast.AST) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.append((node.name, node.lineno, None))
            for part in (*node.decorator_list, *getattr(node, "bases", ())):
                walk(part)
            _global_assignments(node)
            return
        if isinstance(node, (ast.Lambda, *comprehensions)):
            return
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            out.append((node.id, node.lineno, None))
        elif isinstance(node, ast.Import):
            out.extend([(bound_name(a, False), node.lineno, a.name) for a in node.names])
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            out.extend(
                [(bound_name(a, True), node.lineno, module) for a in node.names if a.name != "*"]
            )
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            out.append((node.name, node.lineno, None))
        elif isinstance(node, ast.MatchMapping) and node.rest:
            out.append((node.rest, node.lineno, None))
        for child in ast.iter_child_nodes(node):
            walk(child)

    def _global_assignments(scope: ast.AST) -> None:
        declared = {n for g in ast.walk(scope) if isinstance(g, ast.Global) for n in g.names}
        for node in ast.walk(scope):
            if (
                isinstance(node, ast.Name)
                and isinstance(node.ctx, ast.Store)
                and node.id in declared
            ):
                out.append((node.id, node.lineno, None))

    for statement in tree.body:
        walk(statement)
    return out


def _parse(text: str, where: str) -> ast.Module:
    try:
        return ast.parse(text)
    except SyntaxError as e:
        raise OwppError(f"{where}:{e.lineno}: {e.msg}") from e


@dataclass
class _File:
    """One file of the plugin, and what the bundler found in it."""

    module: str  # as an import names it: function, tool, shared, shared.board, events.cards
    label: str  # as errors name it: shared.py, shared/board.py
    path: Path
    text: str
    tree: ast.Module
    drop: list[tuple[int, int]] = field(default_factory=list)  # the import lines to remove
    needs: list[tuple[str, ast.stmt]] = field(default_factory=list)  # own modules, in order
    from_lib: dict[str, int] = field(default_factory=dict)

    def fail(self, line: int | ast.AST, message: str) -> OwppError:
        line = line if isinstance(line, int) else line.lineno
        return OwppError(f"{self.path}:{line}: {message}")


def own_modules(folder: Path) -> dict[str, Path]:
    """The modules that function.py and tool.py can import from the plugin itself, by the name an
    import gives them: `shared` (shared.py), or `shared.<name>` for each file of shared/, and
    `events.<name>` for each file of events/."""
    found: dict[str, Path] = {}
    for package in PACKAGES:
        inside = folder / package
        files = sorted(inside.rglob("*.py")) if inside.is_dir() else []
        for file in files:
            if file.name == "__init__.py" and file.parent == inside:
                if read_text(file).strip():
                    raise OwppError(
                        f"{file}: the bundler does not run an __init__.py: move its code into a "
                        f"file of {package}/, and import it from there"
                    )
                continue
            if file.parent != inside:
                raise OwppError(f"{file}: {package}/ cannot have folders in it: move the file up")
            if not file.stem.isidentifier() or keyword.iskeyword(file.stem):
                raise OwppError(f"{file}: {file.stem} is not a name that Python can import")
            found[f"{package}.{file.stem}"] = file
    single = folder / f"{SHARED}.py"
    if single.exists():
        if any(module.startswith(f"{SHARED}.") for module in found):
            raise OwppError(
                f"{folder}: has both shared.py and shared/, and Python can import only one of "
                "them: move shared.py into shared/"
            )
        found[SHARED] = single
    return found


def label(module: str) -> str:
    """The file of a module, in the plugin's folder: `shared.board` is shared/board.py."""
    return module.replace(".", "/") + ".py"


def bundled_files(folder: Path, name: str, lib: dict[str, str]) -> list[_File]:
    """`name`.py (function or tool) after the plugin's own modules it needs, each one after those
    that it imports itself, as Python would run them. A module that nothing imports is left out;
    shared.py is always in. `lib` is what owpp.lib exports ({name: library})."""
    modules = own_modules(folder)
    done: dict[str, _File] = {}

    def add(module: str, path: Path, trail: tuple[str, ...]) -> None:
        text = read_text(path)
        file = _File(module, label(module), path, text, _parse(text, f"{path}"))
        _read_imports(file, modules, lib)
        for needed, node in file.needs:
            if needed in (*trail, module):
                circle = [*trail, module, needed]
                circle = circle[circle.index(needed) :]
                raise file.fail(
                    node,
                    f"these files import each other in a circle: {' -> '.join(map(label, circle))}. "
                    "Move what they both need into a file of its own",
                )
            if needed not in done:
                add(needed, modules[needed], (*trail, module))
        done[module] = file

    if SHARED in modules:
        add(SHARED, modules[SHARED], ())
    add(name, folder / f"{name}.py", ())
    return list(done.values())


def flatten(folder: Path, name: str, lib: dict[str, str]) -> tuple[str, dict[str, str]]:
    """The code of `name`.py (function or tool) and of the plugin's own modules it needs, as one
    module: their imports of each other and of owpp.lib removed, ready to go below the libraries.
    Returns the code and the names it imports from owpp.lib, each with where (`path:line`), so the
    caller can check that their libraries are in the bundle."""
    files = bundled_files(folder, name, lib)
    _refuse_unimported(files, lib)
    _refuse_clashes(files)
    from_lib: dict[str, str] = {}
    parts = []
    for file in files:
        from_lib |= {n: f"{file.path}:{line}" for n, line in file.from_lib.items()}
        code = _drop(file.text, file.drop)
        if file is not files[-1]:
            code = f"{code.strip(chr(10))}\n\n\n"
        parts.append(add_label(file.label, code))  # who reads the bundle sees where it comes from
    code = "".join(parts)
    if len(parts) > 1:  # `from __future__` must come before the first file's code
        code = "".join(hoist_future(code))
    return code, from_lib


def _read_imports(file: _File, modules: dict[str, Path], lib: dict[str, str]) -> None:
    """Note the file's imports of owpp.lib and of the plugin's own modules. Refuse each form that
    the bundler cannot remove without leaving a name undefined."""
    fail = file.fail
    top = set(map(id, file.tree.body))
    package = file.module.split(".")[0]
    others = [other for other in SEPARATE if other != file.module]

    def removable(node: ast.ImportFrom, module: str, scope: str) -> None:
        """A top-level `from <module> import NAME`, no `*`, no `as`. `scope` says what is in scope
        instead."""
        if id(node) not in top:
            raise fail(
                node,
                f"`from {module} import` must be at the top level of the file: the bundler "
                f"removes it there, and {scope} are in scope everywhere below",
            )
        for alias in node.names:
            if alias.name == "*":
                raise fail(node, f"`from {module} import *`: name what you use")
            if alias.asname:
                raise fail(
                    node,
                    f"`from {module} import {alias.name} as {alias.asname}`: no `as`. The "
                    f"bundler removes the line, so {alias.asname} would be undefined",
                )
        file.drop.append((node.lineno, node.end_lineno or node.lineno))

    def is_own(root: str) -> bool:
        # A plugin without events/ can import another module of that name.
        return root == SHARED or any(m.split(".")[0] == root for m in modules)

    for node in ast.walk(file.tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root == "owpp":
                    raise fail(node, _owpp_form(f"import {alias.name}"))
                if root in PACKAGES and is_own(root):
                    raise fail(
                        node,
                        f"`import {alias.name}`: write `from {alias.name} import NAME`. The "
                        "bundler removes that line, because the file is already above this one",
                    )
                if root in others:
                    raise _separate(fail, node, file, root)
            continue
        if not isinstance(node, ast.ImportFrom):
            continue
        module = node.module or ""
        root = module.split(".")[0]
        if node.level:  # the bundle is not in a package, so nothing is relative to it
            sibling = root or next((a.name for a in node.names if a.name in others), "")
            if sibling in others:
                raise _separate(fail, node, file, sibling)
            form = f"{package}.<file>" if "." in file.module else SHARED
            raise fail(
                node,
                "a relative import has no package to resolve against once bundled: write "
                f"`from {form} import NAME` for the plugin's own code",
            )
        if root == "owpp":
            if module != LIB:
                raise fail(node, _owpp_form(f"from {module} import ..."))
            removable(node, LIB, "the libraries")
            for alias in node.names:
                if alias.name not in lib:
                    raise fail(node, f"owpp.lib has no {alias.name}")
                file.from_lib.setdefault(alias.name, node.lineno)
        elif root in others:
            raise _separate(fail, node, file, root)
        elif root in PACKAGES and is_own(root):
            if root == EVENTS and package not in (EVENTS, "function"):
                raise fail(
                    node,
                    f"events/ goes only into the function's bundle, so {file.label} cannot import "
                    "from it: move what both need into shared.py or shared/",
                )
            if module not in modules:
                raise fail(node, _no_module(module, node, modules))
            removable(node, module, f"{label(module)}'s names")
            bound = defined(_parse(read_text(modules[module]), f"{modules[module]}"))
            for alias in node.names:
                if alias.name not in bound:
                    raise fail(node, f"{alias.name} is not defined in {label(module)}")
            file.needs.append((module, node))


def _no_module(module: str, node: ast.ImportFrom, modules: dict[str, Path]) -> str:
    """Why `from <module> import ...` names no file of the plugin."""
    name = node.names[0].name
    if f"{module}.{name}" in modules:
        return (
            f"`from {module} import {name}` imports the file {label(f'{module}.{name}')}: import "
            f"the names in it, with `from {module}.{name} import NAME`"
        )
    if module == SHARED and not any(m.startswith(f"{SHARED}.") for m in modules):
        return "`from shared import` but the plugin has no shared.py"
    if "." not in module:
        return f"`from {module} import {name}`: name the file, `from {module}.<file> import {name}`"
    return f"`from {module} import` but the plugin has no {label(module)}"


def _refuse_clashes(files: list[_File]) -> None:
    """A name that two files bind to different things. They are one namespace once bundled, so one
    would replace the other in both. Two files may import the same thing, and each may have the
    module's logger."""
    modules = {file.module for file in files}
    # What each file binds itself: {name: (line, what it imports)}, None for its own code.
    bound: list[tuple[_File, dict[str, tuple[int, str | None]]]] = []
    for file in files:
        names: dict[str, tuple[int, str | None]] = {}
        imported = _imported(file.tree)
        for name, line, module in bindings(file.tree):
            if module not in modules and (name not in names or module is None):
                names[name] = (line, module and imported.get((name, line), module))
        loggers = _loggers(file.tree)
        for before, theirs in bound:
            same = {n for n, made in _loggers(before.tree).items() if loggers.get(n) == made}
            for name in (n for n in names if n in theirs and n not in same):
                line, module = names[name]
                other = theirs[name][1]
                if module is not None and other is not None:
                    if _typing_free(module) == _typing_free(other):
                        continue
                    raise file.fail(
                        line,
                        f"{name} is {module} here, and {other} in "
                        f"{before.label}. They are one namespace once bundled, so one would "
                        "replace the other: import one of them with `as`",
                    )
                how = "defined" if other is None else "imported"
                raise file.fail(
                    line,
                    f"{name} is {how} in {before.label} and bound here too. They are "
                    "one namespace once bundled, so one would replace the other: rename one",
                )
        bound.append((file, names))


# The same type has its name in more than one of these.
_TYPING = re.compile(r"^(typing|typing_extensions|collections\.abc)\.")


def _typing_free(imported: str) -> str:
    return _TYPING.sub("typing.", imported)


def _imported(tree: ast.Module) -> dict[tuple[str, int], str]:
    """What each import binds, by name and line: `from json import loads as f` binds f to
    json.loads. `import a.b` and `import a.c` both bind a."""
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                found[a.asname or a.name.split(".")[0], node.lineno] = (
                    a.name if a.asname else a.name.split(".")[0]
                )
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                found[a.asname or a.name, node.lineno] = f"{node.module}.{a.name}"
    return found


def _loggers(tree: ast.Module) -> dict[str, str]:
    """The names that the module binds once, to a logger: {name: the code}. The same code gives
    the same logger in each file, because __name__ is the bundle's in all of them."""
    counts = Counter(name for name, _, _ in bindings(tree))
    return {
        node.targets[0].id: ast.dump(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and counts[node.targets[0].id] == 1
        and isinstance(node.value, ast.Call)
        and ast.unparse(node.value.func) in ("logging.getLogger", "getLogger")
    }


MIGRATE = "`owpp migrate` adds the imports a plugin written before protocol 0.5 is missing"


def _refuse_unimported(files: list[_File], lib: dict[str, str]) -> None:
    """A library name, or a name of another file, used without being imported. Bundled, it would
    still be in scope, but the file would not read as Python on its own, which is the point of
    importing."""
    own: dict[str, str] = {}  # what a file defines itself: {name: module}
    imported: dict[str, str] = {}
    modules = {file.module for file in files}
    for file in files[:-1]:  # the last one is function.py or tool.py, which nothing imports
        for name, _, module in bindings(file.tree):
            if module is None:
                own.setdefault(name, file.module)
            elif module not in modules:
                imported.setdefault(name, file.module)
    for file in files:
        for name, line in sorted(unbound(file.text).items(), key=lambda item: item[1]):
            if name in own:
                raise file.fail(
                    line,
                    f"{name} is {label(own[name])}'s, used without importing it: add "
                    f"`from {own[name]} import {name}` ({MIGRATE})",
                )
            if name in imported:
                raise file.fail(
                    line,
                    f"{name} is imported in {label(imported[name])}, not here: import it in this "
                    f"file too ({MIGRATE})",
                )
            if name in lib:
                raise file.fail(
                    line,
                    f"{name} is used without importing it: add "
                    f"`from owpp.lib import {name}` ({MIGRATE})",
                )


def _drop(text: str, spans: list[tuple[int, int]]) -> str:
    """`text` without the lines in `spans` (1-based, inclusive). Where the removed lines were set
    off by blank lines on both sides, the two runs meet: the longer one is kept."""
    lines = text.splitlines(keepends=True)
    for start, end in sorted(spans, reverse=True):
        del lines[start - 1 : end]
        first = last = start - 1
        while first > 0 and not lines[first - 1].strip():
            first -= 1
        while last < len(lines) and not lines[last].strip():
            last += 1
        before, after = start - 1 - first, last - (start - 1)
        if before and after:
            del lines[first + max(before, after) : last]
    return "".join(lines)


def strip_relative_imports(text: str, where: str) -> str:
    """A library's text without its top-level relative imports of the other libraries, and
    without an `if _TYPE_CHECKING:` block that holds only such imports. In a bundle the
    libraries are one module, in catalogue order, so the names are already there."""
    tree = _parse(text, where)
    spans = []
    for node in tree.body:
        if (
            isinstance(node, ast.ImportFrom)
            and node.level
            or (
                isinstance(node, ast.If)
                and isinstance(node.test, ast.Name)
                and node.test.id in ("TYPE_CHECKING", "_TYPE_CHECKING")
                and not node.orelse
                and all(isinstance(n, ast.ImportFrom) and n.level for n in node.body)
            )
        ):
            spans.append((node.lineno, node.end_lineno or node.lineno))
    return _drop(text, spans)


def _owpp_form(written: str) -> str:
    return (
        f"`{written}`: owpp is not installed in Open-WebUI, so the only import of it a plugin "
        "can have is `from owpp.lib import NAME`, which the bundler removes"
    )


def _separate(fail, node: ast.AST, file: _File, other: str) -> OwppError:
    if "." in file.module or file.module == SHARED:
        return fail(
            node,
            f"{other}.py is bundled below {file.label}, so {file.label} cannot import from "
            f"{other}.py: move what both need into shared.py or shared/",
        )
    return fail(
        node,
        f"{file.label} and {other}.py are bundled into separate modules, so {file.label} cannot "
        f"import from {other}.py: move what both need into shared.py or shared/",
    )


def undefined(text: str) -> list[str]:
    """Names a whole module (a bundle) looks up that nothing defines: not its top level, a
    `global` in a function, the builtins, or an `"name" in globals()` guard, which marks a name
    used only when something else (an optional library) has defined it."""
    tree = ast.parse(text)
    known = set(dir(builtins)) | set(_walrus_targets(tree))
    for table in _scopes(symtable.symtable(text, "<bundle>", "exec")):
        known.update(
            s.get_name()
            for s in table.get_symbols()
            if s.is_declared_global() and (s.is_assigned() or s.is_imported())
        )
    known.update(n.left.value for n in ast.walk(tree) if _globals_guard(n))
    return [name for name in unbound(text) if name not in known]


def _walrus_targets(node: ast.AST) -> Iterator[str]:
    """The names `:=` binds outside any function: the module's, even from a comprehension."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
        return
    if isinstance(node, ast.NamedExpr):
        yield node.target.id
    for child in ast.iter_child_nodes(node):
        yield from _walrus_targets(child)


def _globals_guard(node: ast.AST) -> bool:
    """`"name" in globals()`."""
    return (
        isinstance(node, ast.Compare)
        and isinstance(node.left, ast.Constant)
        and isinstance(node.left.value, str)
        and len(node.ops) == 1
        and isinstance(node.ops[0], ast.In)
        and isinstance(node.comparators[0], ast.Call)
        and isinstance(node.comparators[0].func, ast.Name)
        and node.comparators[0].func.id == "globals"
    )


def _scopes(table: symtable.SymbolTable) -> Iterator[symtable.SymbolTable]:
    """`table` and the scopes inside it, outermost first. Python 3.14's annotation scopes are
    left out: `unbound` reads annotations from the syntax tree, as every version needs."""
    yield table
    for child in table.get_children():
        if child.get_type() != "annotation":
            yield from _scopes(child)


def unbound(text: str) -> dict[str, int]:
    """Names the module looks up as globals (from any scope) without binding them at its top
    level, with the line of the first such use: what it expects to find already in scope,
    builtins included, and annotations that name nothing in their own scope. Resolved scope by
    scope, as the compiler does (symtable)."""
    top = symtable.symtable(text, "<plugin>", "exec")
    bound = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported()}
    # Per scope (function and class bodies by their first line), the names it reads as globals,
    # and the names it binds itself.
    globals_in: dict[tuple[str, int], set[str]] = {}
    locals_in: dict[tuple[str, int], set[str]] = {}
    for table in _scopes(top):
        key = (table.get_name(), table.get_lineno())
        symbols = table.get_symbols()
        locals_in[key] = {
            s.get_name()
            for s in symbols
            if (s.is_assigned() or s.is_imported() or s.is_parameter())
            and not s.is_declared_global()
        }
        module = table.get_type() == "module"
        # symtable takes a function called `top` for the module, and calls its locals global.
        globals_in[key] = {
            s.get_name()
            for s in symbols
            if s.is_referenced()
            and (module or (s.is_global() and s.get_name() not in locals_in[key]))
        }

    def of(node, table: dict[tuple[str, int], set[str]], default: set[str]) -> set[str]:
        """What `table` has for the scope of a def or class."""
        found = table.get((node.name, node.lineno), default)
        if node.decorator_list:  # symtable gives a decorated def the line of its def
            found = table.get((node.name, node.decorator_list[0].lineno), found)
        return found

    tree = ast.parse(text)
    # Annotations name globals too, even postponed ones (`from __future__ import annotations`)
    # that symtable leaves out: FastAPI and pydantic look them up in the module at run time.
    annotated: dict[str, int] = {}

    def note(annotation: ast.expr | None, visible: set[str]) -> None:
        if annotation is None:
            return
        parts = list(ast.walk(annotation))
        names = [n for n in parts if isinstance(n, ast.Name)]
        # A lambda's or a comprehension's own names, inside the annotation.
        own = {a.arg for a in parts if isinstance(a, ast.arg)}
        own |= {n.id for n in names if isinstance(n.ctx, ast.Store)}
        for name in names:
            if name.id not in visible | own:
                annotated[name.id] = min(annotated.get(name.id, name.lineno), name.lineno)

    def annotations(node: ast.AST, functions: set[str], in_class: set[str]) -> None:
        """Note what annotations name, but for what the enclosing functions bind (`functions`),
        or the class they are directly in (`in_class`)."""
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            functions = functions | {p.name for p in getattr(node, "type_params", ())}
            own = of(node, locals_in, set())
            if isinstance(node, ast.ClassDef):
                inside = (functions, own)
            else:
                for arg in ast.walk(node.args):
                    if isinstance(arg, ast.arg):
                        note(arg.annotation, functions | in_class)
                note(node.returns, functions | in_class)
                inside = (functions | own, set())
            for child in node.body:
                annotations(child, *inside)
            return
        if isinstance(node, ast.AnnAssign):
            note(node.annotation, functions | in_class)
        for child in ast.iter_child_nodes(node):
            annotations(child, functions, in_class)

    annotations(tree, set(), set())
    wanted = (set().union(*globals_in.values()) | set(annotated)) - bound - COMPILER_NAMES
    lines: dict[str, int] = {n: line for n, line in annotated.items() if n in wanted}

    def walk(node: ast.AST, scope: set[str]) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for part in (
                *node.decorator_list,
                *getattr(node, "bases", ()),
                *getattr(node, "keywords", ()),
            ):
                walk(part, scope)
            if not isinstance(node, ast.ClassDef):
                for default in (*node.args.defaults, *node.args.kw_defaults):
                    if default is not None:
                        walk(default, scope)
            inner = of(node, globals_in, scope)
            for child in node.body:
                walk(child, inner)
            return
        is_load = isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        if is_load and node.id in wanted and node.id in scope:
            lines[node.id] = min(lines.get(node.id, node.lineno), node.lineno)
        for child in ast.iter_child_nodes(node):
            walk(child, scope)

    walk(tree, globals_in[("top", 0)] | set(annotated))
    return {name: lines.get(name, 1) for name in sorted(wanted)}

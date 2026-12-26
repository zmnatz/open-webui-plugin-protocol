"""A plugin's use of Open-WebUI's code: what `owpp check` finds missing, what `owpp migrate` renames.

Both read the same things in a file's syntax tree:

- each `open_webui` import, and the name it binds;
- each chain of attributes on such a name (`Chats.get_chat_by_id`, `open_webui.config.X`);
- the strings that name an Open-WebUI setting key or API path.

A name bound more than once in the file (an import in two branches, a parameter of the same name)
is left alone, as is an import or an attribute inside a `try` that catches its error: the code has
a fallback, so the name may be missing on purpose.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from .open_webui_index import PACKAGE, Index
from .open_webui_renames import (
    BUILTIN_TOOLS,
    CONFIG_KEYS,
    LOCAL_TOKEN,
    LOCAL_TOKEN_ADVICE,
    METHODS,
    MODULES,
    NAMES,
    NEW_SYSTEM_PATH,
    OLD_RUNS_PATH,
    OLD_SYSTEM_PATH,
    REMOVED_PATHS,
    RENAMED_IN,
    Rename,
    hint,
    name_rename,
)

_CATCH_IMPORT = frozenset({"ImportError", "ModuleNotFoundError", "Exception", "BaseException"})
_CATCH_ATTRIBUTE = frozenset({"AttributeError", "Exception", "BaseException"})
# The modules the rename tables know, so a chain can be split into its module and its names.
_OLD_MODULES = frozenset({*MODULES, *(m for m, _ in NAMES), *(m for m, _, _ in METHODS)})


def _is_open_webui(module: str | None) -> bool:
    return bool(module) and module.split(".")[0] == PACKAGE


# ---- reading a file ---------------------------------------------------------------------------


def _imports_open_webui(body: list[ast.stmt]) -> bool:
    return any(
        (isinstance(n, ast.Import) and any(_is_open_webui(a.name) for a in n.names))
        or (isinstance(n, ast.ImportFrom) and not n.level and _is_open_webui(n.module))
        for statement in body
        for n in ast.walk(statement)
    )


def _caught(handler: ast.ExceptHandler) -> set[str]:
    if handler.type is None:
        return {"BaseException"}
    types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return {
        t.id if isinstance(t, ast.Name) else t.attr if isinstance(t, ast.Attribute) else ""
        for t in types
    }


@dataclass(frozen=True)
class Bound:
    """A name an `open_webui` import binds: the module, and the name imported from it (None when
    the name is the module itself, or the `open_webui` of a plain `import open_webui.x`)."""

    module: str
    name: str | None
    guarded: bool  # inside a try that catches ImportError


@dataclass
class _File:
    tree: ast.Module
    guards: dict[int, frozenset[str]] = field(default_factory=dict)
    counts: Counter = field(default_factory=Counter)
    bound: dict[str, Bound] = field(default_factory=dict)

    def caught(self, node: ast.AST) -> frozenset[str]:
        return self.guards.get(id(node), frozenset())


def _read(tree: ast.Module) -> _File:
    file = _File(tree)

    def visit(node: ast.AST, caught: frozenset[str]) -> None:
        file.guards[id(node)] = caught
        if isinstance(node, (ast.Try, ast.TryStar)):
            inner = caught.union(*(_caught(h) for h in node.handlers))
            for child in node.body:
                visit(child, frozenset(inner))
            # The handler of a failed `open_webui` import is the fallback for another version.
            fallback = _imports_open_webui(node.body)
            for handler in node.handlers:
                is_fallback = fallback and _caught(handler) & _CATCH_IMPORT
                visit(handler, caught | {"ImportError"} if is_fallback else caught)
            for child in [*node.orelse, *node.finalbody]:
                visit(child, caught)
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            caught = frozenset()  # its body runs later, outside the try
        for child in ast.iter_child_nodes(node):
            visit(child, caught)

    visit(tree, frozenset())

    plain: Counter = Counter()  # bindings of `open_webui` by `import open_webui.x`
    found: dict[str, list[Bound]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            file.counts[node.id] += 1
        elif isinstance(node, ast.arg):
            file.counts[node.arg] += 1
        elif (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            or isinstance(node, ast.ExceptHandler)
            and node.name
            or isinstance(node, (ast.MatchAs, ast.MatchStar))
            and node.name
        ):
            file.counts[node.name] += 1
        elif isinstance(node, ast.Import):
            guarded = bool(file.caught(node) & _CATCH_IMPORT)
            for alias in node.names:
                key = alias.asname or alias.name.split(".")[0]
                file.counts[key] += 1
                if _is_open_webui(alias.name):
                    if alias.asname:
                        found.setdefault(key, []).append(Bound(alias.name, None, guarded))
                    else:
                        plain[key] += 1
                        found.setdefault(key, []).append(Bound(PACKAGE, None, guarded))
        elif isinstance(node, ast.ImportFrom):
            guarded = bool(file.caught(node) & _CATCH_IMPORT)
            for alias in node.names:
                if alias.name == "*":
                    continue
                key = alias.asname or alias.name
                file.counts[key] += 1
                if not node.level and _is_open_webui(node.module):
                    found.setdefault(key, []).append(Bound(node.module, alias.name, guarded))
    for key, bounds in found.items():
        if file.counts[key] == 1:
            file.bound[key] = bounds[0]
        elif key == PACKAGE and file.counts[key] == plain[key]:
            # `import open_webui.config` and `import open_webui.env` bind the same package.
            file.bound[key] = Bound(PACKAGE, None, any(b.guarded for b in bounds))
    return file


def _chains(tree: ast.Module) -> Iterator[tuple[ast.Attribute, ast.Name, list[ast.Attribute]]]:
    """Each longest chain of attributes on a name: the outer node, the name, and the attribute
    nodes from the innermost (`a.b` of `a.b.c`) out."""
    inner = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and id(node) not in inner:
            attrs = []
            current: ast.expr = node
            while isinstance(current, ast.Attribute):
                attrs.append(current)
                current = current.value
            if isinstance(current, ast.Name):
                yield node, current, attrs[::-1]


# ---- what `owpp check` reports ----------------------------------------------------------------


@dataclass(frozen=True)
class Missing:
    """A module, a name in a module, or an attribute of a table that the index does not have."""

    module: str
    name: str | None = None  # None: the module itself is missing
    owner: str | None = None  # the table or class, for an attribute
    version: str = field(default=RENAMED_IN, compare=False)  # the Open-WebUI it is not in

    def rename(self) -> Rename | None:
        if self.name is None:
            return Rename(MODULES[self.module]) if self.module in MODULES else None
        if self.owner is not None:
            return METHODS.get((self.module, self.owner, self.name))
        return name_rename(self.module, self.name)

    def __str__(self) -> str:
        if self.name is None:
            what = f"module `{self.module}`"
        elif self.owner is not None:
            what = f"`{self.owner}.{self.name}` (`{self.module}`)"
        else:
            what = f"`{self.module}.{self.name}`"
        rename = self.rename()
        found = f"{what} is not in Open-WebUI {self.version}"
        return f"{found}: {hint(rename, self.owner)}" if rename else found


def missing(code: str, index: Index) -> list[Missing]:
    """What `code` imports or reads from Open-WebUI that the index does not have, in order."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    file = _read(tree)
    found: list[Missing] = []

    def module_missing(dotted: str) -> Missing | None:
        if index.has_module(dotted):
            return None
        parts = dotted.split(".")
        # The shortest prefix that is missing: that module is the problem.
        for end in range(1, len(parts) + 1):
            prefix = ".".join(parts[:end])
            if not index.has_module(prefix):
                above = ".".join(parts[: end - 1])
                if above and index.has_name(above, parts[end - 1]):
                    return None  # a name, not a module: `import a.b` of a name fails anyway
                return Missing(prefix)
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if file.caught(node) & _CATCH_IMPORT:
                continue
            for alias in node.names:
                if _is_open_webui(alias.name) and (problem := module_missing(alias.name)):
                    found.append(problem)
        elif isinstance(node, ast.ImportFrom) and not node.level and _is_open_webui(node.module):
            if file.caught(node) & _CATCH_IMPORT:
                continue
            problem = module_missing(node.module)
            if problem and problem.module == node.module and node.module in MODULES:
                # A renamed module: each name says where it is now, or why it is left.
                found.extend(Missing(node.module, a.name) for a in node.names if a.name != "*")
                continue
            if problem:
                found.append(problem)
                continue
            for alias in node.names:
                if alias.name != "*" and not index.has_name(node.module, alias.name):
                    found.append(Missing(node.module, alias.name))

    for outer, root, attrs in _chains(tree):
        bound = file.bound.get(root.id)
        if bound is None or bound.guarded or not isinstance(outer.ctx, ast.Load):
            continue
        if file.caught(outer) & _CATCH_ATTRIBUTE:
            continue
        problem = _first_missing(index, bound, [a.attr for a in attrs])
        if problem:
            found.append(problem)
    version = index.version or RENAMED_IN
    return [replace(m, version=version) for m in dict.fromkeys(found)]


def _first_missing(index: Index, bound: Bound, attrs: list[str]) -> Missing | None:
    """The first name of the chain `bound.attrs...` that the index does not have."""
    module, owner = bound.module, bound.name
    if not index.has_module(module):
        return None  # the import is reported
    if owner is not None:
        if index.has_module(f"{module}.{owner}"):
            module, owner = f"{module}.{owner}", None
        elif not index.has_name(module, owner):
            return None  # the import is reported
    for attr in attrs:
        if owner is None:
            if index.has_module(f"{module}.{attr}"):
                module = f"{module}.{attr}"
            elif index.has_name(module, attr):
                owner = attr
            else:
                return Missing(module, attr)
        else:
            known = index.attributes(module, owner)
            if known is not None and not attr.startswith("_") and attr not in known:
                return Missing(module, attr, owner)
            return None
    return None


def _bearer_of(name: str) -> str:
    """A pattern for `'Bearer ' + name` and `Bearer ${name}`."""
    return rf"Bearer\s*(?:['\"]?\s*\+\s*\(?\s*|\$\{{\s*){name}"


def sends_local_token(script: str) -> bool:
    """Whether a script sends `localStorage.token` as a bearer with no fallback: it builds the
    header from the read, or from a variable that holds it and is used more often than it is
    tested (`token ? {Authorization: ...} : {}` falls back to the cookie, which works)."""
    if re.search(_bearer_of(rf"[\w.]*{LOCAL_TOKEN}"), script):
        return True
    for name in set(re.findall(rf"\b(\w+)\s*=[^;=]*?{LOCAL_TOKEN}", script)):
        used = len(re.findall(_bearer_of(rf"{name}\b"), script))
        tested = len(re.findall(rf"\b{name}\s*\?\s*\{{[^}}]*Bearer", script))
        if used > tested:
            return True
    return False


def stale_strings(code: str) -> list[str]:
    """The warnings for strings that Open-WebUI no longer understands: setting keys and API paths."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    found: list[str] = []
    in_fstring = {
        id(part)
        for node in ast.walk(tree)
        if isinstance(node, ast.JoinedStr)
        for part in node.values
    }
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        value = node.value
        if id(node) not in in_fstring and value in CONFIG_KEYS:
            found.append(
                f"setting key {value!r} is not in Open-WebUI {RENAMED_IN}: it is "
                f"{CONFIG_KEYS[value]!r} now: run `owpp migrate`"
            )
        if OLD_SYSTEM_PATH.search(value):
            found.append(
                f"`/api/v1/tasks/` names the System Model's routes, which Open-WebUI {RENAMED_IN} "
                f"moved to `{NEW_SYSTEM_PATH}`: run `owpp migrate`"
            )
        if OLD_RUNS_PATH.search(value):
            found.append(
                f"`/api/tasks` is not in Open-WebUI {RENAMED_IN}: by hand, list the runs at "
                "`/api/v1/runs` (read `runs`), a chat's at `/api/v1/chats/{id}/runs` (read "
                "`run_ids`), and stop one with `POST /api/v1/runs/{run_id}/cancel`"
            )
        for path, (pattern, what) in REMOVED_PATHS.items():
            if pattern.search(value):
                found.append(f"`{path}` is not in Open-WebUI {RENAMED_IN}: {what}")
    return list(dict.fromkeys(found))


def local_token_notes(code: str) -> list[str]:
    """The notes for a page script, kept in a string, that sends `localStorage.token` as a bearer
    with no fallback. A note, not a warning: the code may be fine on an older Open-WebUI."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    found = [
        f"`localStorage.token` is empty in Open-WebUI {RENAMED_IN}, which keeps the browser "
        f"session in an HTTP-only cookie: {LOCAL_TOKEN_ADVICE}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and sends_local_token(node.value)
    ]
    return list(dict.fromkeys(found))


def builtin_tool_names(code: str) -> list[str]:
    """The notes for strings that are the name of a built-in tool Open-WebUI renamed, when the
    code does not define a function of that name itself."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    defined = {
        n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    found = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value in BUILTIN_TOOLS
            and node.value not in defined
        ):
            new, same = BUILTIN_TOOLS[node.value]
            found.append(
                f"{node.value!r} is not a built-in tool in Open-WebUI {RENAMED_IN}: it is "
                f"{new!r} now{'' if same else ', with other arguments'}"
            )
    return list(dict.fromkeys(found))


# ---- what `owpp migrate` rewrites -------------------------------------------------------------


@dataclass
class _Edits:
    source: str
    starts: list[int] = field(default_factory=list)
    spans: dict[tuple[int, int], str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        offset = 0
        for line in self.source.encode("utf-8").split(b"\n"):
            self.starts.append(offset)
            offset += len(line) + 1

    def at(self, line: int, col: int) -> int:
        return self.starts[line - 1] + col

    def text(self, start: int, end: int) -> str:
        return self.source.encode("utf-8")[start:end].decode("utf-8")

    def replace(self, start: int, end: int, text: str) -> None:
        self.spans[(start, end)] = text

    def note(self, node: ast.AST, what: str, rename: Rename, owner: str | None = None) -> None:
        self.notes.append(f"line {node.lineno}: `{what}`: {hint(rename, owner)}")

    def applied(self) -> str:
        raw = self.source.encode("utf-8")
        done = len(raw) + 1
        for (start, end), text in sorted(self.spans.items(), reverse=True):
            if end > done:
                continue  # overlaps an edit already made: keep the first
            raw = raw[:start] + text.encode("utf-8") + raw[end:]
            done = start
        return raw.decode("utf-8")


def rename_open_webui(source: str) -> tuple[str, list[str]]:
    """`source` with each 1:1 rename of Open-WebUI's code (open_webui_renames) made, and a note
    for each use of a renamed name that has no 1:1 replacement (left as it is)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source, []
    file = _read(tree)
    edits = _Edits(source)
    renamed_names: dict[str, str] = {}  # a bound name -> its new name, everywhere in the file
    call_keywords: dict[str, dict[str, str]] = {}  # a bound name -> the keywords its calls rename
    attribute_keywords: dict[int, dict[str, str]] = {}  # id(attribute node) -> keywords

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and not node.level and node.module in _OLD_MODULES:
            _rename_import_from(node, file, edits, renamed_names, call_keywords)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                old = next(
                    (m for m in MODULES if alias.name == m or alias.name.startswith(m + ".")),
                    None,
                )
                if old is None:
                    continue
                start = edits.at(alias.lineno, alias.col_offset)
                end = start + len(alias.name.encode("utf-8"))
                if edits.text(start, end) == alias.name:
                    edits.replace(start, end, MODULES[old] + alias.name[len(old) :])

    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in renamed_names:
            start = edits.at(node.lineno, node.col_offset)
            edits.replace(start, start + len(node.id.encode("utf-8")), renamed_names[node.id])

    for _outer, root, attrs in _chains(tree):
        bound = file.bound.get(root.id)
        if bound is not None and not bound.guarded:
            _rename_chain(bound, root, attrs, edits, attribute_keywords)

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            keywords = call_keywords.get(node.func.id, {})
        else:
            keywords = attribute_keywords.get(id(node.func), {})
        for keyword in node.keywords:
            if keyword.arg in keywords:
                start = edits.at(keyword.lineno, keyword.col_offset)
                end = start + len(keyword.arg.encode("utf-8"))
                if edits.text(start, end) == keyword.arg:
                    edits.replace(start, end, keywords[keyword.arg])

    in_fstring = {
        id(part)
        for node in ast.walk(tree)
        if isinstance(node, ast.JoinedStr)
        for part in node.values
    }
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.lineno == node.end_lineno
        ):
            continue
        new = node.value
        if id(node) not in in_fstring and new in CONFIG_KEYS:
            new = CONFIG_KEYS[new]
        new = OLD_SYSTEM_PATH.sub(NEW_SYSTEM_PATH, new)
        if new == node.value:
            continue
        start = edits.at(node.lineno, node.col_offset)
        end = edits.at(node.end_lineno, node.end_col_offset)
        literal = edits.text(start, end)
        if node.value in CONFIG_KEYS and id(node) not in in_fstring:
            changed = literal.replace(node.value, CONFIG_KEYS[node.value])
        else:
            changed = OLD_SYSTEM_PATH.sub(NEW_SYSTEM_PATH, literal)
        if changed != literal:
            edits.replace(start, end, changed)

    return edits.applied(), edits.notes


def _rename_import_from(
    node: ast.ImportFrom,
    file: _File,
    edits: _Edits,
    renamed_names: dict[str, str],
    call_keywords: dict[str, dict[str, str]],
) -> None:
    """`from old import a, b as c` as one import for each module the names are in now."""
    groups: dict[str, list[str]] = {}
    changed = False
    for alias in node.names:
        rename = name_rename(node.module, alias.name) if alias.name != "*" else None
        text = alias.name + (f" as {alias.asname}" if alias.asname else "")
        if rename is None or rename.name is None:
            groups.setdefault(node.module, []).append(text)
            continue
        if rename.by_hand:
            edits.note(node, f"{node.module}.{alias.name}", rename)
            groups.setdefault(node.module, []).append(text)
            continue
        changed = True
        bound = alias.asname or alias.name
        new = rename.name
        if alias.asname:
            text = new if new == alias.asname else f"{new} as {alias.asname}"
        elif new == alias.name:
            text = new
        elif file.counts[alias.name] == 1 and file.counts[new] == 0:
            renamed_names[alias.name] = new
            bound = new
            text = new
        else:
            text = f"{new} as {alias.name}"  # the name is bound elsewhere too: keep it
        if rename.keywords:
            call_keywords[bound] = rename.keywords
            if bound != (alias.asname or alias.name):
                call_keywords[alias.asname or alias.name] = rename.keywords
        groups.setdefault(rename.module, []).append(text)
    if not changed:
        return
    start = edits.at(node.lineno, node.col_offset)
    end = edits.at(node.end_lineno, node.end_col_offset)
    line_start = edits.starts[node.lineno - 1]
    before = edits.text(line_start, start)
    statements = [f"from {module} import {', '.join(names)}" for module, names in groups.items()]
    joiner = "\n" + before if before.strip() == "" else "; "
    edits.replace(start, end, joiner.join(statements))


def _rename_chain(
    bound: Bound,
    root: ast.Name,
    attrs: list[ast.Attribute],
    edits: _Edits,
    attribute_keywords: dict[int, dict[str, str]],
) -> None:
    """Rename the module, name or method a chain of attributes reads, when it was renamed."""

    def rename_attr(node: ast.Attribute, new: str) -> None:
        end = edits.at(node.end_lineno, node.end_col_offset)
        start = end - len(node.attr.encode("utf-8"))
        if edits.text(start, end) == node.attr:
            edits.replace(start, end, new)

    if bound.name is not None:  # `from module import Table`: Table.method
        rename = METHODS.get((bound.module, bound.name, attrs[0].attr))
        if rename is None:
            return
        if rename.by_hand:
            edits.note(attrs[0], f"{root.id}.{attrs[0].attr}", rename, root.id)
            return
        rename_attr(attrs[0], rename.name)
        attribute_keywords[id(attrs[0])] = rename.keywords
        return

    # A module: find the old module the chain reads, then the name in it.
    parts = [*bound.module.split("."), *(a.attr for a in attrs)]
    base = len(bound.module.split("."))
    for end in range(len(parts), base - 1, -1):
        module = ".".join(parts[:end])
        if module in _OLD_MODULES:
            break
    else:
        return
    used = end - base  # how many attributes name the module
    if module in MODULES and used > 0:
        # `open_webui.tasks.x` after `import open_webui.tasks`: the module part moves too.
        start = edits.at(root.lineno, root.col_offset)
        last = attrs[used - 1]
        stop = edits.at(last.end_lineno, last.end_col_offset)
        if "".join(edits.text(start, stop).split()) == module:
            edits.replace(start, stop, MODULES[module])
    if used >= len(attrs):
        return
    name_node = attrs[used]
    new_module = MODULES.get(module, module)
    rename = NAMES.get((module, name_node.attr))
    if rename is not None:
        what = f"{module}.{name_node.attr}"
        if rename.by_hand:
            edits.note(name_node, what, rename)
        elif rename.module != new_module:
            edits.notes.append(
                f"line {name_node.lineno}: `{what}`: it is `{rename.module}.{rename.name}` now: "
                f"by hand, import it from `{rename.module}`"
            )
        else:
            rename_attr(name_node, rename.name)
            attribute_keywords[id(name_node)] = rename.keywords
        return
    if used + 1 < len(attrs):  # module.Table.method
        method = attrs[used + 1]
        rename = METHODS.get((module, name_node.attr, method.attr))
        if rename is None:
            return
        if rename.by_hand:
            edits.note(method, f"{name_node.attr}.{method.attr}", rename, name_node.attr)
            return
        rename_attr(method, rename.name)
        attribute_keywords[id(method)] = rename.keywords

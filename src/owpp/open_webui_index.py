"""What a plugin can import from the pinned Open-WebUI, and the names in its code that are not there.

`owpp check` resolves each `open_webui` import, and each attribute it reads of an Open-WebUI module
or table (`Chats.get_chat_by_id`), against an index of the pinned Open-WebUI's code that ships in
`open_webui_index.json`. A real import would load Open-WebUI (its database, its environment, its
packages), and the source is a 100 MB download, so the index holds only the names.

`build_index` makes the index from an unpacked `open_webui` package; tools/sync_open_webui.py
writes it when the pin moves, and a test keeps it in step with the pin.

What the index knows about a module:

- `names`: each public name its top level binds, in any branch (def, class, assignment, import).
  A name that starts with `_` is left out of the index, and never reported.
- `open`: a module whose names cannot all be listed (a module `__getattr__`, a star import of a
  module outside Open-WebUI). Any name is taken to be there.
- `objects`: the attributes of each class with no base, and of each module-level instance of one
  (`Chats = ChatTable()`). A class with a base, or a `__getattr__`, is left out: it may have any
  attribute. A name imported from another Open-WebUI module takes that module's entry.
"""

from __future__ import annotations

import ast
import json
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

INDEX_FILE = Path(__file__).with_name("open_webui_index.json")
PACKAGE = "open_webui"

# ---- making the index -------------------------------------------------------------------------


def _module_name(root: Path, path: Path) -> str:
    parts = path.relative_to(root.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _top_level(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """The statements a module runs at its top level, in each branch of an if, try or with."""
    for node in body:
        yield node
        if isinstance(node, (ast.If, ast.For, ast.While, ast.With, ast.AsyncWith)):
            yield from _top_level(node.body)
            yield from _top_level(getattr(node, "orelse", []))
        elif isinstance(node, (ast.Try, ast.TryStar)):
            for block in (node.body, node.orelse, node.finalbody):
                yield from _top_level(block)
            for handler in node.handlers:
                yield from _top_level(handler.body)


def _targets(node: ast.expr) -> Iterator[str]:
    if isinstance(node, ast.Name):
        yield node.id
    elif isinstance(node, (ast.Tuple, ast.List)):
        for item in node.elts:
            yield from _targets(item)
    elif isinstance(node, ast.Starred):
        yield from _targets(node.value)


def _bound(node: ast.stmt) -> Iterator[str]:
    """The names one top-level statement binds."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        yield node.name
    elif isinstance(node, ast.Assign):
        for target in node.targets:
            yield from _targets(target)
    elif isinstance(node, (ast.AnnAssign, ast.AugAssign, ast.For, ast.AsyncFor)):
        yield from _targets(node.target)
    elif isinstance(node, (ast.With, ast.AsyncWith)):
        for item in node.items:
            if item.optional_vars is not None:
                yield from _targets(item.optional_vars)
    elif isinstance(node, ast.Import):
        for alias in node.names:
            yield alias.asname or alias.name.split(".")[0]
    elif isinstance(node, ast.ImportFrom):
        for alias in node.names:
            if alias.name != "*":
                yield alias.asname or alias.name
    elif isinstance(node, ast.TypeAlias):
        yield from _targets(node.name)


def _class_attributes(node: ast.ClassDef) -> list[str] | None:
    """The attributes of a class with no base and no `__getattr__`, else None (it may have any)."""
    if any(not (isinstance(b, ast.Name) and b.id == "object") for b in node.bases) or node.keywords:
        return None
    names: set[str] = set()
    for item in node.body:
        names.update(_bound(item))
    if {"__getattr__", "__getattribute__"} & names:
        return None
    for item in ast.walk(node):
        if (
            isinstance(item, ast.Attribute)
            and isinstance(item.ctx, ast.Store)
            and isinstance(item.value, ast.Name)
            and item.value.id == "self"
        ):
            names.add(item.attr)
    return sorted(names)


def _absolute(module: str, node: ast.ImportFrom, is_package: bool) -> str:
    """The module an import names, with a relative one made absolute."""
    if not node.level:
        return node.module or ""
    base = module.split(".")
    base = base[: len(base) - node.level + (1 if is_package else 0)]
    return ".".join(base + ([node.module] if node.module else []))


def build_index(root: Path | str) -> dict:
    """The index of the `open_webui` package in `root` (the folder named `open_webui`)."""
    root = Path(root)
    parsed: dict[str, tuple[ast.Module, bool]] = {}
    for path in sorted(root.rglob("*.py")):
        name = _module_name(root, path)
        if ".migrations." in f"{name}.":
            continue  # alembic's scripts: never imported by name
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        parsed[name] = (tree, path.name == "__init__.py")

    modules: dict[str, dict] = {}
    star: dict[str, list[str]] = {}  # module -> the Open-WebUI modules it star-imports
    links: dict[str, dict[str, tuple[str, str]]] = {}  # module -> name -> (module, name)
    for name, (tree, is_package) in parsed.items():
        names: set[str] = set()
        objects: dict[str, list[str]] = {}
        classes: dict[str, list[str] | None] = {}
        is_open = False
        for node in _top_level(tree.body):
            names.update(_bound(node))
            if isinstance(node, ast.ClassDef):
                classes[node.name] = _class_attributes(node)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                node.name == "__getattr__"
            ):
                is_open = True
            if isinstance(node, ast.ImportFrom):
                source = _absolute(name, node, is_package)
                for alias in node.names:
                    if alias.name == "*":
                        if source.split(".")[0] == PACKAGE:
                            star.setdefault(name, []).append(source)
                        else:
                            is_open = True
                    elif source.split(".")[0] == PACKAGE:
                        links.setdefault(name, {})[alias.asname or alias.name] = (
                            source,
                            alias.name,
                        )
        for node in _top_level(tree.body):
            # `Chats = ChatTable()`: the instance has the attributes of its class.
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and classes.get(node.value.func.id) is not None
            ):
                objects[node.targets[0].id] = classes[node.value.func.id]
        objects.update({k: v for k, v in classes.items() if v is not None})
        modules[name] = {"names": names, "open": is_open, "objects": objects}

    # A star import brings in the other module's names (and, transitively, its own).
    def expand(name: str, seen: set[str]) -> None:
        for source in star.get(name, []):
            if source in seen or source not in modules:
                modules[name]["open"] = modules[name]["open"] or source not in modules
                continue
            seen.add(source)
            expand(source, seen)
            modules[name]["names"] |= {n for n in modules[source]["names"] if not n.startswith("_")}

    for name in list(star):
        expand(name, {name})

    # A name imported from another Open-WebUI module has the entry it has there.
    def entry(module: str, name: str, seen: frozenset) -> list[str] | None:
        if (module, name) in seen or module not in modules:
            return None
        if name in modules[module]["objects"]:
            return modules[module]["objects"][name]
        link = links.get(module, {}).get(name)
        return entry(*link, seen | {(module, name)}) if link else None

    for module, imported in links.items():
        for name, link in imported.items():
            found = entry(*link, frozenset({(module, name)}))
            if found is not None:
                modules[module]["objects"].setdefault(name, found)

    def public(names) -> list[str]:
        return sorted(n for n in names if not n.startswith("_"))

    return {
        "modules": {
            name: {
                "names": public(m["names"]),
                **({"open": True} if m["open"] else {}),
                **(
                    {"objects": {k: public(v) for k, v in sorted(m["objects"].items())}}
                    if m["objects"]
                    else {}
                ),
            }
            for name, m in sorted(modules.items())
        }
    }


def index_text(index: dict, version: str) -> str:
    """The index as the file holds it, for Open-WebUI `version`: one module on each line, so a
    diff shows what moved."""
    lines = [
        f"  {json.dumps(name)}: {json.dumps(entry, separators=(',', ':'))}"
        for name, entry in index["modules"].items()
    ]
    return f'{{"version": {json.dumps(version)}, "modules": {{\n' + ",\n".join(lines) + "\n}}\n"


# ---- reading it -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Index:
    """The shipped index, or one a test makes: the modules of Open-WebUI `version`."""

    modules: dict[str, dict]
    version: str = ""

    def has_module(self, name: str) -> bool:
        return name in self.modules

    def has_name(self, module: str, name: str) -> bool:
        entry = self.modules[module]
        return (
            name.startswith("_")
            or entry.get("open", False)
            or name in entry["names"]
            or f"{module}.{name}" in self.modules
        )

    def attributes(self, module: str, name: str) -> list[str] | None:
        """The attributes of `module.name` when the index knows them all, else None."""
        return self.modules[module].get("objects", {}).get(name)


@cache
def shipped() -> Index:
    """The index of the pinned Open-WebUI that ships with owpp."""
    data = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
    return Index(data["modules"], data["version"])

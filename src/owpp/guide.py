"""The guide at the top of a bundle: what the file is, its parts, and what to search for in it.

Everything in it is read from the bundle's own code, so it is true of that code, and a plugin that
`owpp import` made from a bundle gets the same guide again. What the code does not show is left
out. A function gets the full guide. A tool gets a short one: what it is, its parts and the
searches.

The guide is `#` comments between the docstring header, which Open-WebUI reads line by line, and
the `from __future__` lines. Its place and its first and last line are owpp.layout's.

**The searches** are what an editor's search finds: the text itself, in upper or lower case, also in
the JSON that the file carries. A tool inside a function's data has a guide too, which names every
text, so there the texts are written with a JSON escape: the data is the same, and a search of the
function does not find them.
"""

from __future__ import annotations

import ast
import re
import textwrap
from collections.abc import Iterator
from dataclasses import dataclass, field

from . import __version__
from .embedding import RESOURCE_KINDS, runtime_data, runtime_text_start
from .layout import (
    GUIDE_END,
    GUIDE_START,
    LABEL,
    header_end,
    json_literal,
    split_guide,
    take_blocks,
)
from .libraries import LIBRARIES, Library, block_data, block_kinds, is_unchanged

# What a reviewer looks for first: running code and programs, files and the environment, the
# network, and what a page does. No quote, backslash or line break: JSON would write it otherwise.
SEARCHES = (
    "subprocess",
    "os.system",
    "os.popen",
    "eval(",
    "exec(",
    "__import__",
    "importlib",
    "pickle",
    "ctypes",
    "open(",
    "os.unlink",
    "os.remove",
    "rmtree",
    ".unlink(",
    ".write_",
    "os.environ",
    "getenv",
    "aiohttp",
    "httpx",
    "requests.",
    "urllib",
    "socket",
    "http://",
    "https://",
    "fetch(",
    "<script",
    "innerHTML",
    "document.cookie",
    "localStorage",
    "add_api_route",
)
_ANY_SEARCH = re.compile("|".join(re.escape(s) for s in SEARCHES), re.IGNORECASE)

_HEADER, _RUNTIME = "docstring header", "plugin runtime"

WIDTH = 96
# More embedded files of one folder than this are named by the folder.
MANY_FILES = 6
_KIND_NAMES = {kind: kind[:-1] for kind in RESOURCE_KINDS}


@dataclass(frozen=True)
class Own:
    """What the bundler knows about the plugin's own code that the bundle does not show. `name`
    and `about` are for code that has no label: an upstream file, or a stub tool. `generated` is
    the code that owpp writes for a plugin with no function.py: a function.py that is the same
    is not called the plugin's."""

    name: str = ""
    about: str = ""
    generated: str = ""


def upstream_file(path: str) -> Own:
    return Own(
        _clean(path), "the plugin's own code, unchanged from the git repository in `source:`"
    )


# ---- the parts of a bundle --------------------------------------------------------------


@dataclass
class _Part:
    """A part of the file from `start` to `end`. `data` holds what it carries as JSON, by the name
    the guide gives it, as the text of the file has it; `rest` is the part without that."""

    name: str
    about: str
    mine: bool  # the plugin's own code, not owpp's
    start: int
    end: int
    library: Library | None = None
    data: dict[str, str] = field(default_factory=dict)
    rest: str | None = None


def _clean(value: object) -> str:
    """`value` on one line, whatever a plugin put in it."""
    return " ".join(str(value).split())


def _files(folder: str, files: dict) -> dict[str, str]:
    return {f"{folder}/{_clean(path)}": json_literal({path: f}) for path, f in files.items()}


def _library_part(lib: Library, block: str, start: int) -> _Part:
    part = _Part(f"{lib.name} library", lib.about, False, start, start + len(block), lib)
    literal, data = block_data(lib, block)
    if not literal:
        return part
    if lib.name == "static":
        part.data = _files("static", data.get("files") or {})
        settings = json_literal({k: v for k, v in data.items() if k != "files"})
        part.rest = block.replace(literal, settings, 1)
        return part
    if lib.name == "templates":
        part.data = _files("templates", data)
    elif lib.name == "assets":
        part.data = _files("assets", data.get("files") or {})
    elif lib.name == "config":
        part.data = {"config.yaml": literal}
    elif lib.name == "tool_calls" and data.get("tool"):
        part.data = {f"real tool {_clean(data['tool'])}": literal}
    if part.data:
        part.rest = block.replace(literal, "", 1)
    return part


def _own_parts(code: str, start: int, end: int, given: Own) -> list[_Part]:
    """The plugin's own code: one part for each label the bundler put above a file. Code that has
    a name already is one part, whatever is in it."""
    if given.name:
        return [_Part(given.name, given.about, True, start, end)]
    labels = list(LABEL.finditer(code, start, end))
    if not labels:
        return [_Part("the plugin's code", "", True, start, end)]
    starts = [start, *(m.start() for m in labels[1:]), end]
    parts = []
    for i, m in enumerate(labels):
        parts.append(_Part(m[1], "", True, starts[i], starts[i + 1]))
    if len(parts) == 1 and given.generated and _same_code(code[start:end], given.generated):
        parts[0].about, parts[0].mine = "owpp wrote it, and it does nothing of its own", False
    return parts


def _same_code(a: str, b: str) -> bool:
    """Whether two texts are the same Python, comments aside."""
    try:
        return ast.dump(ast.parse(a)) == ast.dump(ast.parse(b))
    except SyntaxError:
        return False


def _runtime_part(code: str, start: int, res: dict) -> _Part:
    about = "installs what the plugin comes with, and removes it again"
    part = _Part(_RUNTIME, about, False, start, len(code))
    for kind, items in res.items():
        for item in items:
            literal = json_literal({kind: [item]})
            part.data[f"{_KIND_NAMES[kind]} {_clean(item['id'])}"] = _hide_guides(literal, [item])
    # Without its data line, whose items are `data`.
    line = max(code.rfind("\n_PLUGIN = ", start), start)
    end = code.find("\n", line + 1)
    part.rest = code[start:line] + (code[end:] if end >= 0 else "")
    return part


def _parts(code: str, own: Own) -> list[_Part]:
    """The parts of a bundle that has no guide, in file order. A library or a runtime that is not
    exactly this owpp's is not called owpp's: it is a part of the plugin's own code."""
    header = header_end(code)
    # Blocks are read below a header. Code without one gets one here, and offsets without it.
    shift = 0 if split_guide(code)[0] else len('"""\n"""\n')
    found, _ = take_blocks(('"""\n"""\n' if shift else "") + _as_blocks(code, shift), block_kinds())
    parts, at = [], header
    for i, block in found:
        if not is_unchanged(LIBRARIES[i], block):
            break
        parts.append(_library_part(LIBRARIES[i], block, at))
        at += len(block)
    runtime = runtime_text_start(code)
    end = runtime if runtime >= at else len(code)
    parts += _own_parts(code, at, end, own)
    if end < len(code):
        parts.append(_runtime_part(code, end, runtime_data(code)))
    if header:
        parts.insert(0, _Part(_HEADER, "", True, 0, header))
    return parts


def _as_blocks(code: str, headerless: int) -> str:
    """Blocks in front of headerless code have their blank line below them, not above."""
    if not headerless:
        return code
    at = header_end(code)
    return code[:at] + "\n" + code[at:]


def _jump(code: str, part: _Part) -> str:
    """The text whose first hit below the guide is in `part`: its label, or its first line that no
    earlier part has. "" when there is none. A line that marks a place in a bundle is not used."""
    whole, text = code.lower(), code[part.start : part.end]
    for line in (line.strip() for line in text.splitlines()):
        if not 8 <= len(line) <= 90 or not re.search(r"\w", line) or line.startswith("# ==="):
            continue
        if part.start <= whole.find(line.lower(), header_end(code)) < part.end:
            return line
    return ""


# ---- the search table --------------------------------------------------------------------


def _hits(text: str, inside: str) -> bool:
    return text.lower() in inside.lower()


def _places(text: str, code: str, parts: list[_Part]) -> list[str]:
    """Where `text` is, by the names the guide gives the parts and what they carry."""
    found: list[str] = []
    for part in parts:
        if _hits(text, code[part.start : part.end] if part.rest is None else part.rest):
            found.append(part.name)
        inside = [name for name, literal in part.data.items() if _hits(text, literal)]
        folder = f"{part.library.name}/" if part.library else ""
        if folder and len(inside) > MANY_FILES:
            inside = [f"{folder} ({len(inside)} of its {len(part.data)} files)"]
        found += inside
    return found


# ---- what a function adds ----------------------------------------------------------------

_ITEM_ACCESS = {"public": "for every user", "private": "for admins, unless they share it"}
_ROUTE_ACCESS = {
    None: "for signed-in users",
    "user": "for signed-in users",
    "admin": "for admins only",
    "public": "PUBLIC: also for people who are not signed in",
}
_METHODS = (ast.FunctionDef, ast.AsyncFunctionDef)
_HOOKS = {
    "Filter": ("inlet", "stream", "outlet", "request"),
    "Pipe": ("pipes", "pipe"),
    "Action": ("action",),
    "Event": ("event",),
}
_WHAT = {
    "Filter": "A filter: it reads, and can change, the chats it is on for.",
    "Pipe": "A pipe: it answers chats as a model.",
    "Action": "An action: a button under a reply.",
    "Event": "An event function: Open-WebUI calls it when something happens.",
}


def _class_facts(tree: ast.Module) -> Iterator[str]:
    for cls in tree.body:
        if isinstance(cls, ast.ClassDef) and cls.name in _HOOKS:
            has = {n.name for n in cls.body if isinstance(n, _METHODS)}
            hooks = [name for name in _HOOKS[cls.name] if name in has]
            called = f" Open-WebUI calls its {', '.join(hooks)}." if hooks else ""
            yield _WHAT[cls.name] + called


def _event_facts(tree: ast.Module, constants: dict[str, object]) -> Iterator[str]:
    names = [
        _constant(arg, constants)
        for node in ast.walk(tree)
        if isinstance(node, _METHODS)
        for call in node.decorator_list
        if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "on"
        for arg in call.args
    ]
    if known := list(dict.fromkeys(n for n in names if n)):
        yield f"Its own code acts on these events: {', '.join(known)}."


def _constant(node: ast.expr | None, constants: dict[str, object]) -> str | None:
    """The text `node` is, when it is written there or in a module-level constant."""
    value = (
        node.value
        if isinstance(node, ast.Constant)
        else constants.get(node.id)
        if isinstance(node, ast.Name)
        else None
    )
    return _clean(value) if isinstance(value, str) else None


def _route_facts(tree: ast.Module, constants: dict[str, object]) -> Iterator[str]:
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        name = getattr(call.func, "id", getattr(call.func, "attr", ""))
        if name != "plugin_mount":
            continue
        order = ("app", "router", "prefix", "owner", "name", "access", "guard")
        given = dict(zip(order, call.args, strict=False))
        given |= {k.arg: k.value for k in call.keywords if k.arg}
        prefix = _constant(given.get("prefix"), constants)
        where = f"Routes under {prefix}" if prefix else "Routes under a path that the code computes"
        access, guard = given.get("access"), given.get("guard")
        unpacked = any(k.arg is None for k in call.keywords) or any(
            isinstance(a, ast.Starred) for a in call.args
        )
        if unpacked:
            who = "the code computes who may use them"
        elif guard is not None and not (isinstance(guard, ast.Constant) and guard.value is None):
            who = f"checked by the plugin's own guard, {_clean(ast.unparse(guard))}"
        elif access is None or (isinstance(access, ast.Constant) and access.value is None):
            who = _ROUTE_ACCESS[None]
        else:
            who = _ROUTE_ACCESS.get(
                _constant(access, constants) or "", "the code computes who may use them"
            )
        yield f"{where}, {who}."


def _module_constants(tree: ast.Module) -> dict[str, object]:
    """The module-level names that are given one constant, and nothing else anywhere."""
    values: dict[str, object] = {}
    stores = [
        n.arg if isinstance(n, ast.arg) else n.id
        for n in ast.walk(tree)
        if isinstance(n, ast.arg) or (isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
    ]
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for target in node.targets:
                if isinstance(target, ast.Name) and stores.count(target.id) == 1:
                    values[target.id] = node.value.value
    return values


def _adds(code: str, parts: list[_Part], res: dict) -> list[str]:
    """What the function adds to Open-WebUI, a line for each thing the bundle shows."""
    own = "\n".join(
        code[p.start : p.end] for p in parts if not p.library and p.name not in (_HEADER, _RUNTIME)
    )
    lines: list[str] = []
    try:
        tree = ast.parse(own)
    except SyntaxError:  # `owpp check` reports it
        tree = ast.Module([], [])
    constants = _module_constants(tree)
    libraries = {part.library.name for part in parts if part.library}
    lines += _class_facts(tree)
    if "events" in libraries:
        lines += _event_facts(tree, constants)
    if "routes" in libraries:
        lines += dict.fromkeys(_route_facts(tree, constants))
    for part in parts:
        if not part.library:
            continue
        literal, data = block_data(part.library, code[part.start : part.end])
        if not literal:
            continue
        if part.library.name == "static":
            access = _ROUTE_ACCESS.get(data.get("access"), "the code computes who may use them")
            lines.append(
                f"{_count(data['files'], 'static file')} under {_clean(data['prefix'])}/, {access}."
            )
        elif part.library.name == "assets":
            lines.append(f"In every page of Open-WebUI: {' and '.join(sorted(data['files']))}.")
        elif part.library.name == "jobs" and re.search(r"\bPluginScheduledSync\b", own):
            lines.append(
                f"A repeating sync. Minutes between two: {_clean(data['sync_every_minutes'])}, "
                "unless a valve or the code says otherwise."
            )
    for tool in res["tools"]:
        where = "this file" if tool.get("self") else "in the JSON of the plugin runtime"
        lines.append(f"{_item('tool', tool, 'name')}. Its code is {where}.")
    for kind, title in (("skills", "name"), ("artifacts", "title"), ("prompts", "name")):
        for item in res[kind]:
            lines.append(f"{_item(_KIND_NAMES[kind], item, title)}.")
            if kind == "artifacts" and item.get("tools"):
                called = ", ".join(map(_clean, item["tools"]))
                lines[-1] += f" Its page may call {called}, as the person who opens it."
    lines += [f"{_item('model', item, 'name')}." for item in res["models"]]
    return lines


def _count(things: dict, what: str) -> str:
    return f"{len(things)} {what}{'' if len(things) == 1 else 's'}"


def _item(kind: str, item: dict, title: str) -> str:
    access = _ITEM_ACCESS["public" if item.get("access") == "public" else "private"]
    named = _clean(item.get(title) or "")
    shown = f' "{named}"' if named and named != item["id"] else ""
    return f"The {kind} {_clean(item['id'])}{shown}, {access}"


# ---- writing it ---------------------------------------------------------------------------


# Stands for a space where a line must not break: _names().
_KEEP = "\0"


def _names(names: list[str]) -> str:
    """A list of names, each kept on one line."""
    return ", ".join(name.replace(" ", _KEEP) for name in names)


class _Lines:
    """The guide's text, as comment lines."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def add(self, text: str, first: str = "", then: str | None = None) -> None:
        """`text`, wrapped: `first` before its first line, `then` before each next one."""
        then = " " * len(first) if then is None else then
        wrapped = textwrap.wrap(
            text,
            WIDTH,
            initial_indent=first,
            subsequent_indent=then,
            break_long_words=False,
            break_on_hyphens=False,
        )
        self.lines += [line.replace(_KEEP, " ") for line in wrapped]

    def section(self, title: str) -> None:
        self.lines += ["", title]

    def comments(self) -> str:
        return "".join(f"# {line}".rstrip() + "\n" for line in self.lines)


def _write_parts(out: _Lines, code: str, parts: list[_Part]) -> None:
    out.section("THE PARTS, IN FILE ORDER")
    out.add(
        "To go to a part, search for the text below it. Take the first hit below this guide.",
        "  ",
    )
    for number, part in enumerate(parts, 1):
        whose = "PLUGIN" if part.mine else "owpp"
        about = f": {part.about}" if part.about else ""
        out.add(f"{part.name}{about}", f"  {number:>2}. {whose:<6}  ", " " * 14)
        carried = list(part.data)
        if carried:
            folder = part.library.name if part.library else ""
            shown = (
                f"{_count(part.data, 'file')} of {folder}/"
                if len(carried) > MANY_FILES and folder
                else _names(carried)
            )
            out.add(f"Holds as JSON, on one long line: {shown}", " " * 14)
        if part.library:
            out.lines.append(f"{' ' * 14}ends at:   {part.library.end}")
        elif part.name == _RUNTIME:  # not its whole line, which marks where the runtime starts
            out.lines.append(f"{' ' * 14}starts at: === plugin runtime")
        elif jump := _jump(code, part):
            out.lines.append(f"{' ' * 14}starts at: {jump}")


def _write_searches(out: _Lines, code: str, parts: list[_Part]) -> None:
    out.section("HOW TO CHECK IT")
    out.add(
        "Search the file for each text, in upper or lower case. Hits in this guide do not count. "
        "A text can be harmless, and code can hide what it does: this shows where to look first.",
        "  ",
    )
    rows = {text: _places(text, code, parts) for text in SEARCHES}
    wide = max(len(t) for t in SEARCHES)
    out.lines += ["", f"  {'Search for':<{wide}}  Found only in"]
    for text, places in rows.items():
        if places:
            out.add(_names(places), f"  {text:<{wide}}  ", " " * (wide + 4))
    if nowhere := [text for text, places in rows.items() if not places]:
        out.lines.append("")
        out.lines.append("  Found nowhere:")
        out.add("  ".join(nowhere), "    ")


def _guide(code: str, folder: str, kind: str, own: Own, description: str) -> str:
    parts = _parts(code, own)
    listed = [p for p in parts if p.name != _HEADER]
    out = _Lines()
    out.lines.append("WHAT THIS IS")
    if description:
        out.add(description, "  ")
    out.add(f"owpp {__version__} generated this {kind} from the plugin folder {folder}/.", "  ")
    out.add("Make changes there, not here: the next deploy overwrites this file.", "  ")
    if mine := [p.name for p in listed if p.mine]:
        out.add(
            f"The file is long because it holds all it needs. Read {_names(mine)} first: "
            "that is the plugin's own code. The parts marked owpp are the same in each plugin "
            "that this version of owpp builds, except for the JSON they hold.",
            "  ",
        )
    elif any(p.data for p in listed):
        out.add(
            "The plugin has no code of its own: what is the plugin's is the JSON that the parts "
            "below hold. Read that first.",
            "  ",
        )
    _write_parts(out, code, listed)
    if kind == "function":
        out.section("WHAT IT ADDS TO OPEN-WEBUI, AS FAR AS THE CODE SHOWS")
        for line in _adds(code, parts, runtime_data(code)):
            out.add(line, "  - ")
    _write_searches(out, code, parts)
    if kind == "function":
        out.section("HOW TO CHECK A CHANGE")
        out.add(
            "Compare the parts marked PLUGIN, and the JSON, with the old version. The code of the "
            "libraries and of the plugin runtime changes only with the version of owpp.",
            "  - ",
        )
        out.add(
            "Build the file again from the same commit of the plugin's repository, and compare:",
            "  - ",
        )
        out.lines.append(f"      uvx owpp@{__version__} bundle {folder} --dir <plugins folder>")
        out.add(
            "Open-WebUI rewrites some import lines and makes some methods async when it saves a "
            "function. Only those lines may differ.",
            "  - ",
        )
    return GUIDE_START + "#\n" + out.comments() + GUIDE_END


def add_guide(
    code: str, folder: str, kind: str = "function", own: Own | None = None, description: str = ""
) -> str:
    """The finished bundle `code` with its guide. `folder` is the plugin's, `kind` is function or
    tool, and `description` is the header's."""
    code = _hide_guides(code, runtime_data(code)["tools"])
    guide = _guide(code, folder, kind, own or Own(), _clean(description))
    header = split_guide(code)[0]
    return header + guide + code[len(header) :]


def _hide_guides(code: str, items: list[dict]) -> str:
    """`code` with the guide of each tool in `items`, as its JSON has it, written so that no search
    finds its texts there."""
    for item in items:
        for key in ("content", "stub"):
            guide = split_guide(item.get(key) or "")[1]
            if guide:
                written = json_literal(guide)[3:-3]  # without the quotes of the text and the JSON
                hidden = written
                while _ANY_SEARCH.search(hidden):  # again: `open(` is in `os.popen(` too
                    hidden = _ANY_SEARCH.sub(_escape, hidden)
                code = code.replace(written, hidden)
    return code


def _escape(found: re.Match) -> str:
    return f"\\\\u{ord(found[0][0]):04x}{found[0][1:]}"

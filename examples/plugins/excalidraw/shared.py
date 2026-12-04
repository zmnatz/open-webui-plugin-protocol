# The function's drawing code: constants, the Scene, the model's calls and its view of elements.
# The tool does not use it: it may run in Open-WebUI's tool sandbox (tool.py).

import hashlib
import json
import logging
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from owpp.lib import ChatNotSaved, plugin_chat_read, plugin_chat_update

log = logging.getLogger(__name__)

PREFIX = "/excalidraw"
# Key in show_excalidraw's result: the outlet adds the editor to that reply.
MARKER = "excalidraw_artifact"
# Key under chat.meta that holds the drawing.
META_KEY = "excalidraw"
EXCALIDRAW_VERSION = "0.18.0"
NO_STORE = {"Cache-Control": "no-store"}
_ID = re.compile(r"[A-Za-z0-9_:-]{1,128}")  # chat UUIDs, plus "local:..." temporary chats

_NoChat = ChatNotSaved

# What every tool method answers (tool.py writes it too): the function makes the call.
PENDING = {"excalidraw_call": "pending"}
# The tool's id (plugin.yaml). Open-WebUI puts it in front of a method's name on a clash.
TOOL_ID = "excalidraw"
# How many made calls a drawing remembers (Scene.make).
KEEP_CALLS = 100
# A read's record once its reply is over: the version, not the whole drawing (Scene.make).
READ_DONE = "Read version {version} of the drawing. Call read_excalidraw again to see it now."
NO_CHAT = "No chat id: send a message first, then retry."
NOT_APPLIED = (
    "Not applied: the reply stopped before this change was saved. Ask again if it is still wanted."
)
# The message Open-WebUI adds after tool results that hold images: not the user's. Its start, as
# Open-WebUI writes it (test_the_images_of_a_tool_result_do_not_end_the_reply checks it).
_IMAGES_NOTE = "Here are the images from the tool results above."


@dataclass(frozen=True)
class Call:
    """A drawing call the tool answered with PENDING. `method`: the tool's method, not the name
    the model called it by (method_of). `current`: it is in the reply being written, not in an
    earlier one."""

    id: str
    method: str
    args: dict
    current: bool


class Scene:
    """The chat's drawing, under chat.meta["excalidraw"]; temporary chats keep theirs in memory.

    A scene is {"version", "writer", "elements", "updated_at", "written", "calls"}. Every change
    makes a new version. `written` maps each element id to the version that last added, changed
    or removed it, so an editor save made from an older version keeps what changed since instead
    of overwriting it. `calls` maps each model call made to the result the model read, so a call
    is never made twice.
    """

    @staticmethod
    def empty() -> dict:
        return {"version": 0, "writer": "tool", "elements": [], "written": {}}

    @staticmethod
    async def read(chat_id: str) -> dict:
        """The drawing; raises _NoChat for a chat not saved yet."""
        return _valid(await plugin_chat_read(chat_id, META_KEY)) or Scene.empty()

    @staticmethod
    async def make(chat_id: str | None, calls: list[Call]) -> dict[str, str]:
        """Make the model's calls, in order, as one change of the drawing, and return the result
        the model reads for each, by call id.

        A call already made gets the result recorded then. A call of an earlier reply that was
        never made (the user pressed Stop first) is not made now: the drawing may have changed
        since. The record outlives the reply: the browser keeps its copy of a reply with the
        tool's answers, and a temporary chat sends that copy again, as does a saved chat after
        the browser saves its whole history. Only a change writes the chat. It also shortens the
        reads of earlier replies (READ_DONE) and keeps the last KEEP_CALLS calls."""
        if not chat_id or not _ID.fullmatch(chat_id):
            return dict.fromkeys((c.id for c in calls), NO_CHAT)
        results: dict[str, str] = {}

        def apply(stored: Any, _is_new: bool) -> dict | None:
            scene = _valid(stored) or Scene.empty()
            record = dict(scene.get("calls") or {})
            made = False
            for call in calls:
                if call.id in record:
                    results[call.id] = record[call.id]
                elif not call.current:
                    results[call.id] = NOT_APPLIED
                else:
                    scene, results[call.id] = _make(scene, call)
                    record[call.id] = results[call.id]
                    made = True
            if not made:
                return None
            current = {c.id for c in calls if c.current}
            old = [i for i in record if i not in current]
            gone = set(old[: max(0, len(record) - KEEP_CALLS)])
            record = {
                i: r if i in current else _read_done(r) for i, r in record.items() if i not in gone
            }
            return {**scene, "calls": record}

        try:
            await plugin_chat_update(chat_id, apply, META_KEY)
        except _NoChat as e:
            return dict.fromkeys((c.id for c in calls), str(e))
        return results

    @staticmethod
    async def save_from_editor(
        chat_id: str, client: str, elements: list[dict], base: int | None
    ) -> tuple[dict, bool]:
        """Save the editor's elements, made from version `base` (None: the current one).

        An element added, changed or removed after `base` keeps its stored state; the editor's
        copy of every other element wins. Returns the scene and whether it differs from what
        the editor sent, in which case the editor must show the returned elements."""
        merged = False

        def change(scene: dict) -> list[dict]:
            nonlocal merged
            if base is None or base >= scene["version"]:
                return elements
            result = _rebase(elements, scene["elements"], scene["written"], base)
            merged = result != elements
            return result

        return await _change(chat_id, change, client), merged

    @staticmethod
    def for_model(scene: dict) -> dict:
        """The compact view read_excalidraw gives the model."""
        return {"version": scene["version"], "elements": _simplify(scene["elements"])}


def _make(scene: dict, call: Call) -> tuple[dict, str]:
    """One model call on the drawing: the scene after it, and the result the model reads.
    Arguments the drawing cannot take are an error for this call only."""
    handler = _HANDLERS[call.method]
    try:
        return handler(scene, call.args)
    except (ValueError, TypeError, AttributeError, KeyError) as e:
        return scene, f"Error: {type(e).__name__}: {e}"


def _show(scene: dict, args: dict) -> tuple[dict, str]:
    incoming = _as_list(args.get("elements"))
    if incoming:
        scene = _next(scene, _merge(scene["elements"], incoming), "tool")
    elif scene["version"] == 0:  # no drawing yet: show an empty one
        scene = _next(scene, [], "tool")
    return scene, json.dumps(
        {
            "status": (
                "The editor opens in the Artifacts side panel when your reply "
                "finishes. Do not paste a link for it."
            ),
            "version": scene["version"],
            "note": "Use upsert_excalidraw_elements to change it and read_excalidraw "
            "to see the user's edits.",
            MARKER: True,
        }
    )


def _read(scene: dict, _args: dict) -> tuple[dict, str]:
    return scene, json.dumps(Scene.for_model(scene))


def _upsert(scene: dict, args: dict) -> tuple[dict, str]:
    scene = _next(scene, _merge(scene["elements"], _as_list(args.get("elements"))), "tool")
    return scene, f"Updated. The open editor will show it shortly (version {scene['version']})."


def _replace(scene: dict, args: dict) -> tuple[dict, str]:
    scene = _next(scene, _with_ids(_as_list(args.get("elements"))), "tool")
    return scene, f"Replaced (version {scene['version']})."


def _delete(scene: dict, args: dict) -> tuple[dict, str]:
    drop = set(args.get("ids") or [])
    kept = [
        e for e in scene["elements"] if e.get("id") not in drop and e.get("containerId") not in drop
    ]
    scene = _next(scene, kept, "tool")
    return scene, f"Deleted (version {scene['version']})."


# The tool's methods (tool.py), each with the handler that makes its call (_make). A new method
# goes here and in tool.py.
_HANDLERS: dict[str, Callable[[dict, dict], tuple[dict, str]]] = {
    "show_excalidraw": _show,
    "read_excalidraw": _read,
    "upsert_excalidraw_elements": _upsert,
    "replace_excalidraw_elements": _replace,
    "delete_excalidraw_elements": _delete,
}
METHODS = tuple(_HANDLERS)
# More clashes on one name than a chat has tools (_names).
_MAX_CLASHES = 8


def _names() -> dict[str, str]:
    """Each name Open-WebUI can give the model for one of the tool's methods, with the method.

    When an earlier tool of the chat has the name, Open-WebUI puts the tool id in front, once
    per clash (utils/tools.py, get_tools): "excalidraw_show_excalidraw". It shortens a name over
    64 characters to its first 55, "_" and the first 8 hex of its sha256 (utils/middleware.py)."""
    names = {}
    for method in METHODS:
        for clashes in range(_MAX_CLASHES + 1):
            name = f"{TOOL_ID}_" * clashes + method
            if len(name) > 64:
                name = f"{name[:55]}_{hashlib.sha256(name.encode()).hexdigest()[:8]}"
            names[name] = method
    return names


_NAMES = _names()


def method_of(name: Any) -> str | None:
    """The tool's method that the model called by `name`, renamed or not; None for a name of
    another tool, such as "my_show_excalidraw"."""
    return _NAMES.get(name) if isinstance(name, str) else None


def _read_done(result: str) -> str:
    """A recorded result as an earlier reply's: a read keeps only its version (READ_DONE), so
    the record does not hold a copy of the drawing for each read."""
    try:
        read = json.loads(result)
    except ValueError:
        return result
    if isinstance(read, dict) and read.keys() == {"version", "elements"}:
        return READ_DONE.format(version=read["version"])
    return result


def is_pending(content: Any) -> bool:
    """Whether a tool result is the tool's PENDING answer (Open-WebUI may append context)."""
    return _first_json_object(_text(content)) == PENDING


def calls_in(messages: list[dict]) -> list[Call]:
    """The drawing calls in a request's messages that the tool answered with PENDING, in order."""
    last_user = max(
        (
            i
            for i, m in enumerate(messages)
            if m.get("role") == "user" and not _text(m.get("content")).startswith(_IMAGES_NOTE)
        ),
        default=-1,
    )
    asked = {
        call.get("id"): call.get("function") or {}
        for m in messages
        if m.get("role") == "assistant"
        for call in m.get("tool_calls") or []
    }
    calls = []
    for i, m in enumerate(messages):
        function = asked.get(m.get("tool_call_id")) if m.get("role") == "tool" else None
        method = method_of(function.get("name")) if function else None
        if method and is_pending(m.get("content")):
            args = _arguments(function.get("arguments"))
            calls.append(Call(m["tool_call_id"], method, args, i > last_user))
    return calls


def _arguments(text: Any) -> dict:
    """A tool call's arguments: JSON text in a request, sometimes already a dict."""
    if isinstance(text, dict):
        return text
    try:
        args = json.loads(text or "{}")
    except ValueError:
        return {}
    return args if isinstance(args, dict) else {}


def _first_json_object(text: str) -> Any:
    """The tool result, even if Open-WebUI appended context after it."""
    start = text.find("{")
    if start == -1:
        return None
    try:
        return json.JSONDecoder().raw_decode(text, start)[0]
    except ValueError:
        return None


def _text(value: Any) -> str:
    """Content and output fields are either a string or a list of {"text": ...} parts."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in value)
    return ""


def _valid(scene: Any) -> dict | None:
    if not (isinstance(scene, dict) and isinstance(scene.get("elements"), list)):
        return None
    written = scene.get("written")
    return {**scene, "written": written if isinstance(written, dict) else {}}


def _next(scene: dict, elements: list[dict], writer: str) -> dict:
    """The scene with `elements`, as the next version by `writer`. Records in `written` which
    ids changed; keeps the rest of the scene (the calls made)."""
    version = scene["version"] + 1
    return {
        **scene,
        "version": version,
        "writer": writer,
        "elements": elements,
        "updated_at": int(time.time()),
        "written": _written(scene["written"], scene["elements"], elements, version),
    }


async def _change(chat_id: str, change: Callable, writer: str) -> dict:
    """Apply change(scene), which returns the new elements, under the chat's lock and save them
    as the next version. Raises _NoChat for a chat not saved yet."""

    def apply(saved: Any, _is_new: bool) -> dict:
        scene = _valid(saved) or Scene.empty()
        return _next(scene, change(scene), writer)

    return _valid(await plugin_chat_update(chat_id, apply, META_KEY)) or Scene.empty()


def _written(written: dict, old: list[dict], new: list[dict], version: int) -> dict:
    """`written` with every id added, changed or removed between old and new set to version."""
    before = {e.get("id"): e for e in old}
    after = {e.get("id"): e for e in new}
    touched = {
        i for i in before.keys() | after.keys() if i is not None and before.get(i) != after.get(i)
    }
    return {**written, **dict.fromkeys(touched, version)}


def _rebase(editor: list[dict], stored: list[dict], written: dict, base: int) -> list[dict]:
    """The editor's elements, made from version base, on top of what changed since."""
    since = {i for i, v in written.items() if isinstance(v, int) and v > base}
    stored_by_id = {e.get("id"): e for e in stored}
    out, seen = [], set()
    for e in editor:
        i = e.get("id")
        seen.add(i)
        if i not in since:
            out.append(e)
        elif i in stored_by_id:  # changed since base: the stored copy wins
            out.append(stored_by_id[i])
        # else removed since base: stays removed
    return out + [e for e in stored if e.get("id") in since and e.get("id") not in seen]


# Fields worth showing the model; Excalidraw elements carry ~30 more.
_KEEP = (
    "id",
    "type",
    "x",
    "y",
    "width",
    "height",
    "text",
    "strokeColor",
    "backgroundColor",
    "points",
    "angle",
)


def _simplify(elements: list[dict]) -> list[dict]:
    """Compact view for the model: drop deleted, fold bound text into `label`."""
    labels = {
        e["containerId"]: e.get("text", "")
        for e in elements
        if e.get("type") == "text" and e.get("containerId") and not e.get("isDeleted")
    }
    out = []
    for e in elements:
        if e.get("isDeleted") or (e.get("type") == "text" and e.get("containerId")):
            continue
        s = {k: e[k] for k in _KEEP if k in e}
        label = labels.get(e.get("id")) or (
            e["label"].get("text") if isinstance(e.get("label"), dict) else None
        )
        if label:
            s["label"] = label
        for side in ("start", "end"):
            binding = e.get(f"{side}Binding")
            if isinstance(binding, dict) and binding.get("elementId"):
                s[side] = {"id": binding["elementId"]}
            elif isinstance(e.get(side), dict):
                s[side] = e[side]
        out.append(s)
    return out


def _with_ids(elements: list[dict]) -> list[dict]:
    """Models often omit ids; give each element one so it can be read, updated
    and deleted later. (Nested label/start/end skeleton fields are untouched.)"""
    return [e if e.get("id") else {**e, "id": secrets.token_urlsafe(6)} for e in elements]


def _merge(existing: list[dict], incoming: list[dict]) -> list[dict]:
    """The model's elements laid over the stored ones by id; new ones are added at the end.

    The model names only the fields it changes, so a stored element keeps the rest, such as
    the bindings the editor added. A new `label` replaces the shape's bound text, which the
    editor then makes again from it."""
    incoming = _with_ids(incoming)
    by_id = {e["id"]: e for e in incoming}
    relabelled = {e["id"] for e in incoming if "label" in e}
    merged = []
    for e in existing:
        if e.get("containerId") in relabelled:
            continue
        change = by_id.pop(e.get("id"), None)
        if change is None:
            merged.append(e)
            continue
        new = {**e, **change}
        if change.get("id") in relabelled and isinstance(e.get("boundElements"), list):
            new["boundElements"] = [b for b in e["boundElements"] if b.get("type") != "text"]
        merged.append(new)
    return merged + [e for e in incoming if e["id"] in by_id]


def _as_list(elements: Any) -> list[dict]:
    """Models pass elements as a list, one object, or JSON text; accept all."""
    if isinstance(elements, str):
        elements = json.loads(elements)
    if isinstance(elements, dict):
        elements = [elements]
    return [json.loads(e) if isinstance(e, str) else e for e in elements or []]

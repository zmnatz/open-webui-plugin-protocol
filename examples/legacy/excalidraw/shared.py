# The drawing code of the function and the tool: constants, the Scene, the model's calls and its
# view of elements.

import json
import logging
import re
import secrets
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from owpp.lib import ChatNotSaved, plugin_chat_read, plugin_chat_update, plugin_publish

log = logging.getLogger(__name__)

PREFIX = "/excalidraw"
# Key in show_excalidraw's result: the outlet adds the editor to that reply.
MARKER = "excalidraw_artifact"
# Key under chat.meta that holds the drawing.
META_KEY = "excalidraw"
EXCALIDRAW_VERSION = "0.18.0"
NO_STORE = {"Cache-Control": "no-store"}
_ID = re.compile(r"[A-Za-z0-9_:-]{1,128}")  # chat UUIDs, plus "temporary:..." chats

_NoChat = ChatNotSaved

NO_CHAT = "No chat id: send a message first, then retry."


def _editor_artifact(chat_id: str) -> str:
    """The artifact that opens this chat's editor in the Artifacts panel."""
    src = f"{PREFIX}/view/{quote(chat_id, safe='')}"
    return (
        f'<iframe src="{src}" title="Excalidraw" '
        'style="position:fixed;inset:0;width:100%;height:100%;border:0" '
        'allow="clipboard-read; clipboard-write"></iframe>'
    )


class Scene:
    """The chat's drawing, under chat.meta["excalidraw"]; temporary chats keep theirs in memory.

    A scene is {"version", "writer", "elements", "updated_at", "written"}. Every change makes a
    new version. `written` maps each element id to the version that last added, changed or
    removed it, so an editor save made from an older version keeps what changed since instead of
    overwriting it.
    """

    @staticmethod
    def empty() -> dict:
        return {"version": 0, "writer": "tool", "elements": [], "written": {}}

    @staticmethod
    def channel(chat_id: str) -> str:
        """Where a change of this chat's drawing is announced (the pubsub library)."""
        return f"excalidraw:{chat_id}"

    @staticmethod
    async def announce(chat_id: str, scene: dict) -> None:
        """Tell the open editors of the chat that the drawing has this version. The scene itself
        stays in the chat: a notice that is lost costs the editor one check of the version."""
        await plugin_publish(Scene.channel(chat_id), {"version": scene["version"]})

    @staticmethod
    async def read(chat_id: str) -> dict:
        """The drawing; raises _NoChat for a chat not saved yet."""
        return _valid(await plugin_chat_read(chat_id, META_KEY)) or Scene.empty()

    @staticmethod
    async def call(chat_id: str | None, handler: "Handler", args: dict) -> str:
        """Make one of the model's calls (a tool method's handler) as one change of the drawing,
        and return the result the model reads. A call that changes nothing writes nothing."""
        if not chat_id or not _ID.fullmatch(chat_id):
            return NO_CHAT
        result, changed = "", False

        def apply(stored: Any, _is_new: bool) -> dict | None:
            nonlocal result, changed
            scene = _valid(stored) or Scene.empty()
            new, result = _make(scene, handler, args)
            changed = new is not scene
            return new if changed else None

        try:
            scene = await plugin_chat_update(chat_id, apply, META_KEY)
        except _NoChat as e:
            return str(e)
        if changed:
            await Scene.announce(chat_id, _valid(scene) or Scene.empty())
        return result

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


# A model call on the drawing: the scene after it, and the result the model reads.
Handler = Callable[[dict, dict], tuple[dict, str]]


def _make(scene: dict, handler: Handler, args: dict) -> tuple[dict, str]:
    """One model call on the drawing. Arguments the drawing cannot take are an error for this
    call only."""
    try:
        return handler(scene, args)
    except (ValueError, TypeError, AttributeError, KeyError) as e:
        return scene, f"Error: {type(e).__name__}: {e}"


def show_call(scene: dict, args: dict) -> tuple[dict, str]:
    incoming = _as_list(args.get("elements"))
    if incoming:
        scene = _next(scene, _merge(scene["elements"], incoming), "tool")
    elif scene["version"] == 0:  # no drawing yet: show an empty one
        scene = _next(scene, [], "tool")
    status = "The editor opens in the Artifacts side panel when your reply finishes. Do not paste a link for it."
    if args.get("paste"):  # no outlet runs for this reply, so the model adds the editor
        status = (
            "The editor does not open by itself here. Put this block in your reply, "
            f"unchanged, to open it:\n\n```html\n{_editor_artifact(args['paste'])}\n```"
        )
    return scene, json.dumps(
        {
            "status": status,
            "version": scene["version"],
            "note": "Use upsert_excalidraw_elements to change it and read_excalidraw "
            "to see the user's edits.",
            MARKER: True,
        }
    )


def read_call(scene: dict, _args: dict) -> tuple[dict, str]:
    return scene, json.dumps(Scene.for_model(scene))


def upsert_call(scene: dict, args: dict) -> tuple[dict, str]:
    scene = _next(scene, _merge(scene["elements"], _as_list(args.get("elements"))), "tool")
    return scene, f"Updated. The open editor will show it shortly (version {scene['version']})."


def replace_call(scene: dict, args: dict) -> tuple[dict, str]:
    scene = _next(scene, _with_ids(_as_list(args.get("elements"))), "tool")
    return scene, f"Replaced (version {scene['version']})."


def delete_call(scene: dict, args: dict) -> tuple[dict, str]:
    drop = set(args.get("ids") or [])
    kept = [
        e for e in scene["elements"] if e.get("id") not in drop and e.get("containerId") not in drop
    ]
    scene = _next(scene, kept, "tool")
    return scene, f"Deleted (version {scene['version']})."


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
    ids changed."""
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

    scene = _valid(await plugin_chat_update(chat_id, apply, META_KEY)) or Scene.empty()
    await Scene.announce(chat_id, scene)
    return scene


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
    out += [e for e in stored if e.get("id") in since and e.get("id") not in seen]
    # The editor makes a shape's label a text element of its own, with an id that the model never
    # saw. When the model removes the shape, the label would stay on its own: remove it too.
    shapes = {e.get("id") for e in out}
    return [e for e in out if e.get("containerId") is None or e.get("containerId") in shapes]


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

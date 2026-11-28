# Shared by the function and the tool: constants, the Scene and the model's view of elements.

import json
import logging
import re
import secrets
import time
from collections.abc import Callable
from typing import Any

from owpp.lib import ChatNotSaved, plugin_chat_read, plugin_chat_update

log = logging.getLogger(__name__)

PREFIX = "/excalidraw"
# Key the tool sets in show_excalidraw's result: the outlet adds the editor to that reply.
MARKER = "excalidraw_artifact"
# Key under chat.meta that holds the drawing.
META_KEY = "excalidraw"
EXCALIDRAW_VERSION = "0.18.0"
NO_STORE = {"Cache-Control": "no-store"}
_ID = re.compile(r"[A-Za-z0-9_:-]{1,128}")  # chat UUIDs, plus "local:..." temporary chats

_NoChat = ChatNotSaved


class Scene:
    """The chat's drawing, under chat.meta["excalidraw"]; temporary chats keep theirs in memory.

    A scene is {"version", "writer", "elements", "updated_at", "written"}. Every change goes
    through one of the operations below and makes a new version. `written` maps each element id
    to the version that last added, changed or removed it, so an editor save made from an older
    version keeps what changed since instead of overwriting it.

    Each operation returns the scene now in effect, and raises _NoChat for a chat not saved yet.
    """

    @staticmethod
    def empty() -> dict:
        return {"version": 0, "writer": "tool", "elements": [], "written": {}}

    @staticmethod
    async def read(chat_id: str) -> dict:
        return _valid(await plugin_chat_read(chat_id, META_KEY)) or Scene.empty()

    @staticmethod
    async def show(chat_id: str, elements: Any = None) -> dict:
        """Add the model's elements, or create an empty drawing; nothing changes otherwise."""
        incoming = _as_list(elements)

        def change(scene: dict, new: bool) -> list[dict] | None:
            if incoming:
                return _merge(scene["elements"], incoming)
            return [] if new else None

        return await _change(chat_id, change, "tool")

    @staticmethod
    async def upsert(chat_id: str, elements: Any) -> dict:
        """Update the model's elements by id and add the rest; others are untouched."""
        incoming = _as_list(elements)
        return await _change(chat_id, lambda scene, _: _merge(scene["elements"], incoming), "tool")

    @staticmethod
    async def replace(chat_id: str, elements: Any) -> dict:
        incoming = _with_ids(_as_list(elements))
        return await _change(chat_id, lambda _scene, _new: incoming, "tool")

    @staticmethod
    async def delete(chat_id: str, ids: list[str]) -> dict:
        """Remove elements by id, with the text bound to them."""
        drop = set(ids)
        return await _change(
            chat_id,
            lambda scene, _: [
                e
                for e in scene["elements"]
                if e.get("id") not in drop and e.get("containerId") not in drop
            ],
            "tool",
        )

    @staticmethod
    async def save_from_editor(
        chat_id: str, client: str, elements: list[dict], base: int | None
    ) -> tuple[dict, bool]:
        """Save the editor's elements, made from version `base` (None: the current one).

        An element added, changed or removed after `base` keeps its stored state; the editor's
        copy of every other element wins. Returns the scene and whether it differs from what
        the editor sent, in which case the editor must show the returned elements."""
        merged = False

        def change(scene: dict, _new: bool) -> list[dict]:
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


def _valid(scene: Any) -> dict | None:
    if not (isinstance(scene, dict) and isinstance(scene.get("elements"), list)):
        return None
    written = scene.get("written")
    return {**scene, "written": written if isinstance(written, dict) else {}}


async def _change(chat_id: str, change: Callable, writer: str) -> dict:
    """Apply change(scene, is_new), which returns the new elements, under the chat's lock and save a new version, or
    keep the scene when it returns None. Records in `written` which ids the change touched."""

    def apply(saved: Any, is_new: bool) -> dict | None:
        scene = _valid(saved)
        new = is_new or scene is None
        scene = scene or Scene.empty()
        elements = change(scene, new)
        if elements is None:
            return None
        version = scene["version"] + 1
        return {
            "version": version,
            "writer": writer,
            "elements": elements,
            "updated_at": int(time.time()),
            "written": _written(scene["written"], scene["elements"], elements, version),
        }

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

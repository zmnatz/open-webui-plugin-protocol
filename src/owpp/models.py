"""The prompts and workspace models a plugin comes with, as the runtime installs them
(docs/plugin-format.md): `prompts/<command>.md`, and `models:` in plugin.yaml with each model's
instructions in `models/<id>.md`.

A model never says which base model it is built on: the author cannot know what an instance has.
It says what it prefers and needs, and the runtime picks one there (docs/runtime.md#models)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

from . import envtemplate
from .errors import OwppError
from .manifest import coalesce, read_text, text_of

VALID_ID = re.compile(r"[a-z0-9_-]+")
VALID_PLUGIN = re.compile(r"[a-z_][a-z0-9_]*")
_FRONT = re.compile(r"---\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)", re.S | re.M)
_ACCESS = (None, "public", "private")

MODEL_KEYS = (
    "name",
    "description",
    "access",
    "base",
    "uses",
    "knowledge",
    "params",
    "capabilities",
    "tags",
    "suggestions",
)
BASE_KEYS = ("prefer", "needs", "required")
USE_KEYS = ("plugin", "tools", "skills", "function", "required")


# Keep both in step with runtime/plugin_runtime.py (a test compares them).
def base_valve(model_id: str) -> str:
    return "MODEL_BASE_" + model_id.upper().replace("-", "_")


def knowledge_valve(model_id: str) -> str:
    return "MODEL_KNOWLEDGE_" + model_id.upper().replace("-", "_")


def _known(where: str, value: dict, keys: tuple[str, ...]) -> None:
    extra = sorted(str(k) for k in set(value) - set(keys))
    if extra:
        raise OwppError(f"{where}: unknown key {', '.join(extra)} (known: {', '.join(keys)})")


def _strings(where: str, value: Any) -> list[str]:
    """A list of texts, or one text. Nothing is an empty list."""
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    if not all(isinstance(i, str | int | float) and not isinstance(i, bool) for i in items):
        raise OwppError(f"{where} must be a list of texts")
    texts = [text_of(i).strip() for i in items]
    if not all(texts):
        raise OwppError(f"{where} has an empty entry")
    return list(dict.fromkeys(texts))


def _mapping(where: str, value: Any) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise OwppError(f"{where} must be a map")
    return value


def _flag(where: str, value: Any) -> bool:
    if value is not None and not isinstance(value, bool):
        raise OwppError(f"{where} must be true or false")
    return bool(value)


def _access(where: str, value: Any) -> str:
    if value not in _ACCESS:
        raise OwppError(f"{where}: access must be public or private")
    return value or "private"


def _markdown(folder: Path, name: str) -> dict[str, Path]:
    """{id: file} of the .md files right in `folder`/`name`."""
    root = folder / name
    if not root.is_dir():
        return {}
    with os.scandir(root) as it:
        entries = sorted(it, key=lambda e: e.name)
    found = {}
    for entry in entries:
        if not entry.is_file(follow_symlinks=False) or not entry.name.endswith(".md"):
            continue
        item = entry.name.removesuffix(".md")
        if not VALID_ID.fullmatch(item):
            raise OwppError(
                f"{folder.name}/{name}/{entry.name}: the name may only use a-z, 0-9, _ and -"
            )
        found[item] = Path(entry.path)
    return found


# ---- prompts -----------------------------------------------------------------------


def plugin_prompts(folder: Path) -> list[dict]:
    """The plugin's prompts/<command>.md files: {id, name, tags, access, content}. Front matter
    may give a `name`, `tags` and `access: public`; the rest is the prompt, as written."""
    prompts = []
    for command, path in _markdown(folder, "prompts").items():
        where = f"{folder.name}/prompts/{path.name}"
        text = read_text(path)
        m = _FRONT.match(text)
        front: Any = {}
        if m:
            try:
                front = yaml.safe_load(m.group(1))
            except yaml.YAMLError as e:
                raise OwppError(f"{where}: its front matter is not valid YAML ({e})") from e
            text = text[m.end() :]
        front = _mapping(f"{where}: its front matter", front)
        _known(where, front, ("name", "tags", "access"))
        if not text.strip():
            raise OwppError(f"{where}: the prompt is empty")
        prompts.append(
            {
                "id": command,
                "name": text_of(coalesce(front.get("name"), command)),
                "tags": _strings(f"{where}: tags", front.get("tags")),
                "access": _access(where, front.get("access")),
                "content": text.strip(),
            }
        )
    return prompts


def prompt_text(prompt: dict) -> str:
    """The prompts/<command>.md that `plugin_prompts` reads as `prompt`."""
    front = {"name": prompt["name"]}
    if prompt.get("tags"):
        front["tags"] = prompt["tags"]
    if prompt.get("access") == "public":
        front["access"] = "public"
    head = yaml.safe_dump(front, sort_keys=False, allow_unicode=True)
    return f"---\n{head}---\n\n{prompt['content']}\n"


# ---- models ------------------------------------------------------------------------


def _base(where: str, value: Any) -> dict:
    base = _mapping(where, value)
    _known(where, base, BASE_KEYS)
    return {
        "prefer": _strings(f"{where}.prefer", base.get("prefer")),
        "needs": _strings(f"{where}.needs", base.get("needs")),
        "required": _flag(f"{where}.required", base.get("required")),
    }


def _uses(where: str, value: Any) -> list[dict]:
    """The `uses:` entries: a plugin's id (all it has), or {plugin, tools, skills, function,
    required}. Without `uses:`, a model uses its own plugin."""
    if value is None:
        value = ["self"]
    if not isinstance(value, list):
        raise OwppError(f"{where} must be a list of plugin ids")
    uses = []
    for entry in value:
        entry = {"plugin": entry} if isinstance(entry, str) else entry
        if not isinstance(entry, dict) or not isinstance(entry.get("plugin"), str):
            raise OwppError(f"{where}: each entry is a plugin id, or a map with `plugin:`")
        plugin = entry["plugin"].lower()
        _known(f"{where}: {plugin}", entry, USE_KEYS)
        if not VALID_PLUGIN.fullmatch(plugin):
            raise OwppError(f"{where}: {plugin!r} is not a plugin id")
        if any(u["plugin"] == plugin for u in uses):
            raise OwppError(f"{where} names {plugin} twice")
        use = {
            "plugin": plugin,
            "required": _flag(f"{where}: {plugin}: required", entry.get("required")),
        }
        for kind in ("tools", "skills"):
            if kind in entry:
                ids = _strings(f"{where}: {plugin}: {kind}", entry[kind])
                use[kind] = [i.lower() for i in ids]
        if "function" in entry:
            use["function"] = _flag(f"{where}: {plugin}: function", entry["function"])
        uses.append(use)
    return uses


def _knowledge(where: str, value: Any) -> list:
    """Knowledge base ids or names. One that is `${NAME}` is read from Open-WebUI's environment there."""
    ids: list = []
    for text in _strings(where, value):
        problems = envtemplate.problems(text)
        if problems:
            raise OwppError(f"{where}: {problems[0]}")
        m = envtemplate.TEMPLATE.fullmatch(text)
        if m:
            ids.append({"env": m.group(1), "default": m.group(2)})
        elif "${" in text:
            raise OwppError(f"{where}: {text!r}: a template must be the whole entry")
        else:
            ids.append(text)
    return ids


def model_files(folder: Path) -> dict[str, Path]:
    """{model id: file} of the plugin's models/<id>.md files, which hold the system prompts."""
    return _markdown(folder, "models")


def plugin_models(folder: Path, manifest: dict) -> list[dict]:
    """The models of `models:`, as the runtime installs them (plugin_runtime.py)."""
    where = f"{folder.name}/plugin.yaml: models"
    declared = _mapping(f"{folder.name}/plugin.yaml: `models:`", manifest.get("models"))
    texts = model_files(folder)
    for model_id in texts:
        if model_id not in declared:
            raise OwppError(
                f"{folder.name}/models/{model_id}.md has no model {model_id} in `models:`"
            )
    models: list[dict] = []
    for key, settings in declared.items():
        model_id, at = str(key), f"{where}.{key}"
        if not VALID_ID.fullmatch(model_id):
            raise OwppError(f"{at}: a model id may only use a-z, 0-9, _ and -")
        for other in models:
            if base_valve(other["id"]) == base_valve(model_id):
                raise OwppError(f"{at} and {other['id']} would have the same valves; rename one")
        settings = _mapping(at, settings)
        if "base_model_id" in settings or "base_model" in settings:
            raise OwppError(
                f"{at}: a plugin cannot name its base model, as each instance has others; use "
                "`base: {prefer: [...]}`"
            )
        _known(at, settings, MODEL_KEYS)
        params = dict(_mapping(f"{at}.params", settings.get("params")))
        if "system" in params:
            raise OwppError(f"{at}.params: the system prompt goes in models/{model_id}.md")
        if model_id in texts:
            params["system"] = read_text(texts[model_id]).strip()
        capabilities = _mapping(f"{at}.capabilities", settings.get("capabilities"))
        for name, value in capabilities.items():
            _flag(f"{at}.capabilities.{name}", value)
        meta: dict[str, Any] = {}
        if settings.get("description") is not None:
            meta["description"] = " ".join(text_of(settings["description"]).split())
        suggestions = _strings(f"{at}.suggestions", settings.get("suggestions"))
        if suggestions:
            meta["suggestion_prompts"] = [{"title": ["", ""], "content": s} for s in suggestions]
        models.append(
            {
                "id": model_id,
                "name": text_of(coalesce(settings.get("name"), model_id)),
                "access": _access(at, settings.get("access")),
                "params": params,
                "meta": meta,
                "capabilities": {str(k): v for k, v in capabilities.items()},
                "tags": _strings(f"{at}.tags", settings.get("tags")),
                "base": _base(f"{at}.base", settings.get("base")),
                "uses": _uses(f"{at}.uses", settings.get("uses")),
                "knowledge": _knowledge(f"{at}.knowledge", settings.get("knowledge")),
            }
        )
    return models


def knowledge_templates(manifest: dict) -> list[str]:
    """The knowledge ids of `models:` as written, for the list of variables a plugin reads."""
    models = manifest.get("models")
    found = []
    for settings in models.values() if isinstance(models, dict) else []:
        value = settings.get("knowledge") if isinstance(settings, dict) else None
        found += [str(v) for v in (value if isinstance(value, list) else [value]) if v]
    return found


def model_settings(model: dict) -> dict:
    """The `models:` entry that `plugin_models` reads as `model`."""
    out: dict[str, Any] = {"name": model["name"]}
    if "description" in model["meta"]:
        out["description"] = model["meta"]["description"]
    if model["access"] == "public":
        out["access"] = "public"
    base = {k: v for k, v in model["base"].items() if v}
    if base:
        out["base"] = base
    uses = []
    for use in model["uses"]:
        entry = {k: v for k, v in use.items() if k != "required" or v}
        uses.append(entry if len(entry) > 1 else use["plugin"])
    if uses != ["self"]:
        out["uses"] = uses
    if model["knowledge"]:
        out["knowledge"] = [
            k
            if isinstance(k, str)
            else f"${{{k['env']}{'' if k['default'] is None else ':-' + k['default']}}}"
            for k in model["knowledge"]
        ]
    params = {k: v for k, v in model["params"].items() if k != "system"}
    for key, value in (
        ("params", params),
        ("capabilities", model["capabilities"]),
        ("tags", model["tags"]),
        ("suggestions", [s["content"] for s in model["meta"].get("suggestion_prompts", [])]),
    ):
        if value:
            out[key] = value
    return out


def model_notes(plugin_id: str, installed: dict[str, dict]) -> list[str]:
    """What a public model of `plugin_id` refers to that not every user may use. `installed` is
    {plugin id: its runtime data} of the plugins at hand."""
    notes = []
    for model in installed[plugin_id]["models"]:
        if model["access"] != "public":
            continue
        for use in model["uses"]:
            data = installed.get(plugin_id if use["plugin"] == "self" else use["plugin"])
            named = any(kind in use for kind in ("tools", "skills", "function"))
            for kind in ("tools", "skills") if data else ():
                for item in data[kind]:
                    if item["access"] == "public" or named and item["id"] not in use.get(kind, []):
                        continue
                    notes.append(
                        f"model {model['id']} is public, but its {kind[:-1]} {item['id']} is not: "
                        f"other users get the model without that {kind[:-1]}"
                    )
    return notes


def missing_plugins(plugin_id: str, models: list[dict], present: set[str]) -> list[str]:
    """The plugins that a model of `plugin_id` requires and that are not in `present`."""
    return sorted(
        {
            use["plugin"]
            for model in models
            for use in model["uses"]
            if use["required"] and use["plugin"] not in {"self", plugin_id, *present}
        }
    )

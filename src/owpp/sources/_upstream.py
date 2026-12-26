"""A whole plugin folder taken from git: `source: {git, ref, path, plugin: true}`.

The folder at `path` is an owpp plugin itself (it has a plugin.yaml). Its files are written to a
folder named after the local plugin (in `.owpp/modules/`, else a scratch folder), with the local
manifest's few overrides applied to its plugin.yaml, and a local config.yaml and models/<id>.md
put in place of the upstream's. That folder is then bundled, checked and tested like any local plugin, by the owpp that reads it. Nothing in it is
run while bundling: only its files are read.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from ..errors import OwppError
from ..manifest import SOURCED_OVERRIDES as OVERRIDES
from ..manifest import Value, get, is_plain_path, read_manifest, read_text, value_bytes
from ..models import model_files

# The settings of a model that are merged key by key; the others are replaced.
MERGED_MODEL_KEYS = ("base", "params", "capabilities")


def is_plugin_source(manifest: dict) -> bool:
    """Whether the manifest takes a whole plugin folder from git."""
    return get(manifest.get("source"), "plugin") is True


def merge(upstream: dict, local: dict) -> dict:
    """The upstream manifest with the local one's overrides (SOURCED_OVERRIDES) and
    `models:` applied; valves are merged key by key."""
    merged = dict(upstream)
    for block, keys in OVERRIDES.items():
        mine = local.get(block)
        if not isinstance(mine, dict) or not mine:
            continue
        theirs = merged.get(block)
        if not isinstance(theirs, dict):
            raise OwppError(f"the upstream plugin has no `{block}:` for the local one to change")
        section = dict(theirs)
        for key in keys:
            if key not in mine:
                continue
            if (
                key == "valves"
                and isinstance(section.get("valves"), dict)
                and isinstance(mine[key], dict)
            ):
                section["valves"] = {**section["valves"], **mine[key]}
            else:
                section[key] = mine[key]
        merged[block] = section
    if local.get("models") is not None:
        merged["models"] = _merge_models(upstream.get("models"), local["models"])
    return merged


def _merge_models(upstream: object, local: object) -> dict:
    """The upstream's `models:` with the local settings of each model laid over its own."""
    if not isinstance(local, dict):
        raise OwppError("the local `models:` must be a map")
    models = dict(upstream) if isinstance(upstream, dict) else {}
    for model_id, mine in local.items():
        _check_model(model_id, models)
        if mine is None:
            continue
        if not isinstance(mine, dict):
            raise OwppError(f"the local models.{model_id} must be a map")
        theirs = models[model_id]
        settings = dict(theirs) if isinstance(theirs, dict) else {}
        for key, value in mine.items():
            before = settings.get(key)
            if key in MERGED_MODEL_KEYS and isinstance(before, dict) and isinstance(value, dict):
                settings[key] = {**before, **value}
            else:
                settings[key] = value
        models[model_id] = settings
    return models


def _check_model(model_id: object, models: object) -> None:
    if not isinstance(models, dict) or model_id not in models:
        has = ", ".join(map(str, models)) if isinstance(models, dict) and models else "none"
        raise OwppError(
            f"the upstream plugin has no model {model_id} for the local one to change (it has: {has})"
        )


def write_upstream(root: Path, folder: Path, manifest: dict, files: dict[str, Value], where: str):
    """Write the upstream folder's `files` ({path inside it: content}) to `root`, then its
    plugin.yaml merged with the local `manifest`, and the local config.yaml and models/<id>.md files."""
    if "plugin.yaml" not in files:
        raise OwppError(
            f"{folder.name}: {where} has no plugin.yaml, so it is not an owpp plugin; "
            "take its files with `function: {file}`, `tool: {file}` or `skills:` instead"
        )
    for rel, value in files.items():
        if not is_plain_path(rel):
            raise OwppError(f"{folder.name}: {where}{rel} is not a plain path")
        path = root.joinpath(*rel.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        data = value_bytes(value)
        path.write_bytes(data)
        if data.startswith(b"#!"):  # git's file mode is not fetched; a script keeps its x bit
            path.chmod(0o755)
    label = f"{folder.name}: the upstream {where}plugin.yaml"
    try:
        upstream = read_manifest(root)
    except OwppError as e:
        raise OwppError(f"{label}: {e}") from e
    if is_plugin_source(upstream):
        raise OwppError(f"{label} takes a whole plugin from git itself; point at that one instead")
    try:
        merged = merge(upstream, manifest)
        prompts = model_files(folder)
        for model_id in prompts:
            _check_model(model_id, merged.get("models"))
    except OwppError as e:
        raise OwppError(f"{label}: {e}") from e
    (root / "plugin.yaml").write_text(
        yaml.safe_dump(merged, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    config = folder / "config.yaml"
    if config.is_file():
        (root / "config.yaml").write_text(read_text(config), encoding="utf-8")
    for model_id, path in prompts.items():
        (root / "models").mkdir(exist_ok=True)
        (root / "models" / f"{model_id}.md").write_text(read_text(path), encoding="utf-8")
    read_manifest(root)  # the merged manifest is still a valid one

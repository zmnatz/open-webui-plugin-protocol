# Plugin files library (docs/libraries.md), inserted by `include: [files]`.
# Read a file from the container's disk at run time, for example a config file that is mounted
# into the Open-WebUI container and that a sync or a job works from. Files that ship with the
# plugin belong in config.yaml, templates/ or static/.

import asyncio as _asyncio
import json as _json
from pathlib import Path as _Path

_FILE_REQUIRED = object()


def _file_parse(path, data: bytes):
    kind = path.suffix.lower()
    try:
        text = data.decode("utf-8-sig")
        if kind == ".json":
            return _json.loads(text)
    except ValueError as e:  # not UTF-8, or not JSON
        raise ValueError(f"{path}: {e}") from None
    if kind not in (".yaml", ".yml"):
        return text

    import yaml

    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as e:
        # Not str(e): it quotes the line, which may hold a secret, and this ends up in a log.
        mark = getattr(e, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark else ""
        raise ValueError(f"{path}: not valid YAML{where}") from None
    if value is None:
        raise ValueError(f"{path}: the file is empty")
    return value


async def plugin_load_file(path, default=_FILE_REQUIRED):
    """The file at `path` in the container, read again on each call and off the event loop:
    parsed for .json, .yaml and .yml, else its text. A missing file raises FileNotFoundError, or
    gives `default` when there is one. A file that cannot be read raises OSError, and one that
    is not valid (or is empty YAML) ValueError, `default` or not, so a sync stops before it
    writes or prunes anything."""
    path = _Path(path)
    try:
        data = await _asyncio.to_thread(path.read_bytes)
    except FileNotFoundError:
        if default is _FILE_REQUIRED:
            raise
        return default
    return _file_parse(path, data)


# end plugin files library

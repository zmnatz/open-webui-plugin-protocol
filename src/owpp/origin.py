"""Where a deployed plugin folder can be read again: its repository, its path in it and a
digest of its files. `owpp deploy` records this in the function's `meta.origin`."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from .runtime.lib.plugin_origin import plugin_folder_digest


def web_url(remote: str) -> str:
    """A git remote as the http(s) URL of its repository, without any credentials; "" for a
    remote that is not on a host (a local path)."""
    scp = re.fullmatch(r"(?:[\w.-]+@)?([\w.-]{2,}):(?!//)(.+)", remote)
    if scp:
        host, path, scheme = scp[1], scp[2], "https"
    else:
        parts = urlsplit(remote)
        if parts.scheme not in ("https", "http", "ssh") or not parts.hostname:
            return ""
        host, path = parts.hostname, parts.path
        scheme = "https"
        if parts.scheme != "ssh":
            scheme = parts.scheme
            host += f":{parts.port}" if parts.port else ""
    return f"{scheme}://{host}/{path.strip('/').removesuffix('.git')}"


def _git(folder: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def plugin_origin(folder: Path) -> dict | None:
    """{git, path, digest} for a plugin folder that git holds as it is on disk. None outside a
    repository with an `origin` remote, and for a folder with uncommitted changes: rebuilding
    it from the repository would undo them."""
    remote = _git(folder, "remote", "get-url", "origin")
    url = web_url(remote) if remote else ""
    path = _git(folder, "rev-parse", "--show-prefix")
    if not url or path is None:
        return None
    tracked = _git(folder, "ls-files", "-z", "--", ".")
    if _git(folder, "status", "--porcelain", "--", ".") != "" or not tracked:
        return None
    digest = plugin_folder_digest(folder, [n for n in tracked.split("\0") if n])
    return {"git": url, "path": path.strip("/"), "digest": digest}

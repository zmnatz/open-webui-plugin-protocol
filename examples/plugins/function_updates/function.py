# Checks the other functions that name a git repository for updates, on a schedule, and serves
# an admin page with their state and a button to update each one.

from __future__ import annotations

import asyncio
import fnmatch
import hashlib
import html
import importlib
import io
import json
import logging
import re
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from owpp.lib import (
    PLUGIN_FUNCTION_ID,
    PluginAdmin,
    PluginScheduledSync,
    on,
    plugin_app,
    plugin_artifact_state,
    plugin_folder_digest,
    plugin_mount,
    plugin_stored_valves,
    plugin_sync_minutes,
    plugin_template_text,
)

log = logging.getLogger(__name__)

_INDEX = plugin_template_text("index.html")  # templates/index.html, filled in per request below

# The largest function file it downloads. Open-WebUI functions are single files.
MAX_BYTES = 2 * 1024 * 1024
# Installed at the first Update, not named in the header: a failed install there would stop
# Open-WebUI loading this function, also for those who never rebuild an owpp plugin.
OWPP_REQUIREMENT = "owpp>=0.11.2"
# The largest repository archive it downloads, and the most it unpacks from one.
MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 200 * 1024 * 1024

SHA = re.compile(rb"([0-9a-f]{40}) HEAD(?:\x00|\n)")

# Statuses, as the page shows them.
UP_TO_DATE = "up to date"
AVAILABLE = "update available"
UPDATED = "updated"
SKIPPED = "skipped"
ERROR = "error"
NO_FILE = "no file"
OWPP = "owpp"  # deployed by owpp from a pinned commit; `owpp pull` moves it


# ---- what a function names --------------------------------------------------------------


def raw_url(url: str) -> str | None:
    """The URL of the function's file itself, or None when the URL names no file."""
    parts = urlsplit(url.strip())
    if not parts.path.endswith(".py"):
        return None  # a repository, a folder or a file that is not a function
    if parts.scheme not in ("http", "https"):
        return None
    path = [p for p in parts.path.split("/") if p]
    if parts.netloc in ("github.com", "www.github.com"):
        # github.com/<owner>/<repo>/blob/<ref>/<path> is a page; its raw file is elsewhere.
        if len(path) >= 5 and path[2] in ("blob", "raw"):
            owner, repo, _, ref, *rest = path
            return f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{'/'.join(rest)}"
        return None  # a repository or a folder, not a file
    if "/-/blob/" in parts.path:  # GitLab and Gitea-style pages
        return url.strip().replace("/-/blob/", "/-/raw/", 1)
    if "/src/branch/" in parts.path:  # Gitea and Forgejo
        return url.strip().replace("/src/branch/", "/raw/branch/", 1)
    return url.strip()


def patterns(value: str) -> list[str]:
    return [p.strip() for p in value.split(",") if p.strip()]


def matches(function_id: str, globs: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(function_id, g) for g in globs)


def version_key(value: str):
    """A version as something to compare, or None when it is not a version."""
    try:
        from packaging.version import InvalidVersion, Version
    except ImportError:  # pragma: no cover - Open-WebUI depends on packaging
        return None
    try:
        return Version(str(value).strip())
    except InvalidVersion:
        return None


def is_newer(remote: str, local: str, remote_content: str, local_content: str) -> bool:
    """Whether the upstream file is an update: a higher version, or, without two versions to
    compare, different code."""
    a, b = version_key(remote), version_key(local)
    if a is not None and b is not None:
        return a > b
    return remote_content.strip() != local_content.strip()


def scope(function_id: str, valves) -> str:
    """Why the valves leave a function alone, or "" when it is checked."""
    if matches(function_id, patterns(valves.BLOCK_FUNCTIONS)):
        return "in BLOCK_FUNCTIONS"
    allow = patterns(valves.ALLOW_FUNCTIONS)
    if allow and not matches(function_id, allow):
        return "not in ALLOW_FUNCTIONS"
    return ""


# ---- upstream ---------------------------------------------------------------------------


async def fetch_text(url: str, timeout: int) -> str:
    import aiohttp

    client_timeout = aiohttp.ClientTimeout(total=timeout)
    async with (
        aiohttp.ClientSession(timeout=client_timeout, trust_env=True) as session,
        session.get(url) as response,
    ):
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} from {url}")
        body = bytearray()
        # One read() returns only what has arrived, so read in parts to the end.
        async for part in response.content.iter_chunked(65536):
            body += part
            if len(body) > MAX_BYTES:
                raise RuntimeError(f"{url} is larger than {MAX_BYTES // 1024} KB")
    return body.decode("utf-8")


async def remote_head(git: str, timeout: int) -> str:
    """The commit at the default branch of a repository, from git's smart HTTP refs list."""
    if urlsplit(git).scheme not in ("http", "https"):
        raise RuntimeError(
            f"cannot read {git}: only http:// or https:// repositories can be checked"
        )
    url = f"{git.rstrip('/')}/info/refs?service=git-upload-pack"
    text = await fetch_text(url, timeout)
    found = SHA.search(text.encode())
    if not found:
        raise RuntimeError(f"{git} lists no HEAD")
    return found.group(1).decode()


def normalized(content: str) -> str:
    """The code as Open-WebUI stores it, so upstream and installed code compare equal."""
    from open_webui.utils.plugin import upgrade_source

    return upgrade_source(content)


# ---- rebuilding what owpp deployed -------------------------------------------------------


def archive_url(git: str, ref: str, token: str) -> tuple[str, str]:
    """Where a repository's files at `ref` are as a .tar.gz, and the token to send there.
    REPO_TOKEN is a GitHub token, so it goes to GitHub's API and nowhere else."""
    parts = urlsplit(git)
    if parts.scheme not in ("http", "https"):
        raise RuntimeError(f"cannot read {git}: only http:// or https:// repositories")
    repo = git.rstrip("/").removesuffix(".git")
    if parts.netloc == "github.com":
        name = parts.path.strip("/").removesuffix(".git")
        if token:
            return f"https://api.github.com/repos/{name}/tarball/{ref}", token
        return f"https://codeload.github.com/{name}/tar.gz/{ref}", ""
    if "gitlab" in parts.netloc:
        return f"{repo}/-/archive/{ref}/archive.tar.gz", ""
    return f"{repo}/archive/{ref}.tar.gz", ""  # Gitea and Forgejo


def repo_files(git: str, ref: str, valves, cache: dict) -> dict[str, bytes]:
    """Every regular file of a repository at `ref`, by path. Read in memory: nothing from
    the archive is written where its names say."""
    if (git, ref) in cache:
        return cache[(git, ref)]
    url, token = archive_url(git, ref, valves.REPO_TOKEN.strip())
    request = urllib.request.Request(url)
    if token:  # not repeated to where GitHub redirects
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=valves.REQUEST_TIMEOUT) as response:
            data = response.read(MAX_ARCHIVE_BYTES + 1)
    except OSError as e:
        raise RuntimeError(f"cannot download {git}: {e}") from e
    if len(data) > MAX_ARCHIVE_BYTES:
        raise RuntimeError(f"{git} is larger than {MAX_ARCHIVE_BYTES >> 20} MB")
    files, size = {}, 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            # The first folder of an archive is the repository itself.
            path = member.name.partition("/")[2]
            if not member.isfile() or not path or ".." in path.split("/"):
                continue
            size += member.size
            if size > MAX_UNPACKED_BYTES:
                raise RuntimeError(f"{git} unpacks to more than {MAX_UNPACKED_BYTES >> 20} MB")
            files[path] = archive.extractfile(member).read()
    cache[(git, ref)] = files
    return files


def write_folder(origin: dict, folder: Path, valves, cache: dict) -> None:
    """Writes the deployed plugin folder, as its repository's default branch holds it."""
    prefix = f"{origin['path']}/" if origin["path"] else ""
    files = repo_files(origin["git"], "HEAD", valves, cache)
    for path, data in files.items():
        if path.startswith(prefix):
            target = folder / path[len(prefix) :]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    if not (folder / "plugin.yaml").is_file():
        raise RuntimeError(f"{origin['git']} has no plugin.yaml in {origin['path'] or 'its root'}")


def read_origin(function_id: str, origin: dict, valves, cache: dict) -> tuple[str, str]:
    """(digest, version) of the deployed folder as the repository holds it now."""
    import yaml

    with tempfile.TemporaryDirectory() as work:
        folder = Path(work) / function_id
        write_folder(origin, folder, valves, cache)
        manifest = yaml.safe_load((folder / "plugin.yaml").read_text()) or {}
        version = (manifest.get("function") or {}).get("version")
        return plugin_folder_digest(folder), str(version or "")


def load_owpp() -> tuple:
    """(bundle_function, file_value, Sources) of the owpp package, installed first when it is
    missing, as Open-WebUI installs a function's requirements."""
    from open_webui.utils.plugin import install_frontmatter_requirements

    try:
        install_frontmatter_requirements(OWPP_REQUIREMENT)  # does nothing where it is off
        importlib.invalidate_caches()
        # The bundler allows only `from owpp.lib import`: other plugins run without owpp.
        bundle = importlib.import_module("owpp.bundle")
        manifest = importlib.import_module("owpp.manifest")
        sources = importlib.import_module("owpp.sources")
    except Exception as e:
        raise RuntimeError(
            f"cannot install or import {OWPP_REQUIREMENT}. Open-WebUI installs nothing with "
            "OFFLINE_MODE on, or ENABLE_PIP_INSTALL_FRONTMATTER_REQUIREMENTS off"
        ) from e
    return bundle.bundle_function, manifest.file_value, sources.Sources


def build_origin(function_id: str, origin: dict, valves) -> tuple[str, str, dict]:
    """(code, digest, pins): the plugin bundled by owpp, as `owpp deploy` would."""
    bundle_function, file_value, Sources = load_owpp()

    cache: dict = {}

    def fetch(git: str, sha: str, paths: list[str]) -> dict:
        # What a plugin's `source:` takes, from the archive of its pinned commit.
        files, found = repo_files(git, sha, valves, cache), {}
        for entry in paths:
            if entry.endswith("/"):
                prefix = "" if entry == "./" else entry
                found |= {p: file_value(d) for p, d in files.items() if p.startswith(prefix)}
            elif entry in files:
                found[entry] = file_value(files[entry])
            else:
                raise RuntimeError(f"{entry} not found in {git} at {sha[:7]}")
        return found

    with tempfile.TemporaryDirectory() as work:
        folder = Path(work) / function_id  # owpp takes the plugin's id from its folder
        write_folder(origin, folder, valves, cache)
        digest = plugin_folder_digest(folder)
        with Sources(fetch) as sources:
            resolved = sources.resolve(folder)
            code = bundle_function(resolved)
            if code is None:
                raise RuntimeError("the plugin no longer has a function")
            return code, digest, dict(resolved.pins)


# ---- one check --------------------------------------------------------------------------


def repository_of(manifest: dict, keys: list[str]) -> str:
    for key in keys:
        value = manifest.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


async def behind_pins(sources: dict, timeout: int) -> list[str]:
    """The repositories whose default branch is past the pinned commit."""
    behind = []
    for label, sha in sources.items():
        git = label.split(" ", 1)[0]
        head = await remote_head(git, timeout)
        if head != sha:
            behind.append(f"{git} @ {head[:7]}")
    return behind


async def update_from_origin(function, entry: dict, origin: dict, valves, user) -> dict:
    """Rebuilds the plugin from its repository with owpp and installs it."""
    code, digest, pins = await asyncio.to_thread(build_origin, function.id, origin, valves)

    from open_webui.utils.plugin import extract_frontmatter

    version = str(extract_frontmatter(code).get("version") or "")
    changes = {"origin": {**origin, "digest": digest}}
    if pins:
        changes["sources"] = pins
    await install(function, code, user, changes)
    return {
        **entry,
        "installed": version,
        "upstream": version,
        "status": UPDATED,
        "detail": f"rebuilt from its repository (was {entry['installed'] or 'no version'})",
    }


async def check_function(
    function, valves, *, force: bool = False, user=None, cache: dict | None = None
) -> dict | None:
    """One function's state, or None when it names no repository. With AUTO_UPDATE (or
    `force`) it also installs the upstream file."""
    meta = function.meta.model_dump() if hasattr(function.meta, "model_dump") else {}
    manifest = meta.get("manifest") or {}
    raw_sources = meta.get("sources")
    sources = (
        raw_sources
        if isinstance(raw_sources, dict) and raw_sources and meta.get("managed_by")
        else None
    )
    origin = meta.get("origin") if meta.get("managed_by") else None
    if not (isinstance(origin, dict) and origin.get("git") and "path" in origin):
        origin = None
    repository = repository_of(manifest, patterns(valves.REPO_KEYS))
    if not repository and not sources and not origin:
        return None

    entry = {
        "id": function.id,
        "name": function.name,
        "type": function.type,
        "active": bool(function.is_active),
        "installed": str(manifest.get("version") or ""),
        "upstream": "",
        # The actual source is the repository the plugin's `source:` pins. The repository that
        # deployed it (meta.origin) is only where the plugin.yaml lives, so it is shown only
        # when nothing is pinned.
        "repository": ", ".join(dict.fromkeys(s.split(" ", 1)[0] for s in sources))
        if sources
        else origin["git"]
        if origin
        else repository,
        "owpp": bool(sources or origin),
        "origin": bool(origin),
        "status": "",
        "detail": "",
    }
    reason = scope(function.id, valves)
    if reason:
        return {**entry, "status": SKIPPED, "detail": reason}
    if meta.get("managed_by") and not sources and not origin:
        # Also a bundle: the file its header names would replace it without its libraries.
        detail = "owpp deployed it with no pinned source: update it with owpp"
        return {**entry, "status": SKIPPED, "detail": detail}

    timeout = valves.REQUEST_TIMEOUT
    try:
        if origin and sources and not force:
            # The actual source is what the plugin pins: check that, and never the repository
            # that deployed it (often private, and only where plugin.yaml lives).
            behind = await behind_pins(sources, timeout)
            entry["installed"] = ", ".join(sha[:7] for sha in sources.values())
            if not behind:
                return {**entry, "status": UP_TO_DATE, "upstream": entry["installed"]}
            return {
                **entry,
                "status": OWPP,
                "upstream": ", ".join(behind),
                "detail": "newer upstream than your repository pins: run `owpp pull`",
            }
        if origin:
            cache = {} if cache is None else cache
            if force:
                return await update_from_origin(function, entry, origin, valves, user)
            digest, version = await asyncio.to_thread(
                read_origin, function.id, origin, valves, cache
            )
            if digest != origin.get("digest"):
                return {
                    **entry,
                    "status": AVAILABLE,
                    "upstream": f"{version} ({digest[:7]})".strip(),
                    "detail": "its folder changed in the repository: press Update",
                }
            behind = await behind_pins(sources or {}, timeout)
            if behind:
                return {
                    **entry,
                    "status": OWPP,
                    "upstream": ", ".join(behind),
                    "detail": "newer upstream than your repository pins: run `owpp pull`",
                }
            return {**entry, "status": UP_TO_DATE, "upstream": entry["installed"]}

        if sources:
            # owpp built this function from a pinned commit; the bundle cannot be fetched.
            behind = await behind_pins(sources, timeout)
            entry["installed"] = ", ".join(sha[:7] for sha in sources.values())
            if not behind:
                return {**entry, "status": UP_TO_DATE, "upstream": entry["installed"]}
            return {
                **entry,
                "status": OWPP,
                "upstream": ", ".join(behind),
                "detail": "run `owpp pull`, then deploy with a newer owpp to update from here",
            }

        url = raw_url(repository)
        if url is None:
            return {**entry, "status": NO_FILE, "detail": "the URL names no .py file to fetch"}
        content = await fetch_text(url, timeout)

        from open_webui.utils.plugin import extract_frontmatter

        upstream = str(extract_frontmatter(content).get("version") or "")
        entry["upstream"] = upstream or hashlib.sha256(content.encode()).hexdigest()[:7]
        newer = is_newer(upstream, entry["installed"], normalized(content), function.content)
        if not (newer or force):
            return {**entry, "status": UP_TO_DATE}
        if not ((valves.AUTO_UPDATE and valves.ALLOW_UPDATES) or force):
            return {**entry, "status": AVAILABLE}
        await install(function, content, user)
        return {
            **entry,
            "installed": entry["upstream"],
            "status": UPDATED,
            "detail": f"was {entry['installed'] or '(none)'}",
        }
    except Exception as e:
        log.warning("Function Checker: %s: %s", function.id, e)
        return {**entry, "status": ERROR, "detail": str(e)}


async def install(function, content: str, user=None, changes: dict | None = None) -> None:
    """Saves the new code through Open-WebUI's own update, as an admin's save does: it loads
    the module, keeps a version in the function's history and sends function.updated."""
    from open_webui.models.functions import FunctionForm, FunctionMeta
    from open_webui.models.users import Users
    from open_webui.routers.functions import update_function_by_id

    actor = await Users.get_user_by_id(user.id if user else function.user_id)
    if actor is None:  # the function's owner is gone: act as the first admin
        actor = await Users.get_super_admin_user()
    if actor is None:
        raise RuntimeError("no admin user found to record the update")
    meta = function.meta.model_dump() if hasattr(function.meta, "model_dump") else {}
    form = FunctionForm(
        id=function.id,
        name=function.name,
        content=content,
        meta=FunctionMeta(**{**meta, **(changes or {})}),
        commit_message="Function Checker: installed from its repository",
    )
    request = SimpleNamespace(app=plugin_app())  # the update reads only request.app
    await update_function_by_id(request, function.id, form, actor, None)
    log.info("Function Checker: %s updated", function.id)


# ---- the state the page shows -----------------------------------------------------------


def state_key(function_id: str) -> str:
    return f"{function_id}.status"


async def read_state(function_id: str) -> dict:
    from open_webui.models.config import Config

    state = await Config.get(state_key(function_id), None)
    return state if isinstance(state, dict) else {"checked_at": 0, "functions": []}


async def write_state(function_id: str, state: dict) -> None:
    from open_webui.models.config import Config

    await Config.upsert({state_key(function_id): state})


def summary_of(state: dict) -> dict:
    """The data the artifact page and Home widget read (pushed into artifact state)."""
    updates = [
        {
            "id": e["id"],
            "title": e["name"] or e["id"],
            "installed": e.get("installed") or "",
            "upstream": e.get("upstream") or "",
            "status": e.get("status") or "",
        }
        for e in state.get("functions", [])
        if e.get("status") in (AVAILABLE, OWPP)
    ]
    # A check that could not read its repository is not "up to date": say so.
    errors = [
        {"id": e["id"], "title": e["name"] or e["id"], "detail": (e.get("detail") or "")[:200]}
        for e in state.get("functions", [])
        if e.get("status") == ERROR
    ]
    return {"checked_at": state.get("checked_at", 0), "updates": updates, "errors": errors}


async def publish_state(state: dict) -> None:
    try:
        await plugin_artifact_state("updates", {"summary": summary_of(state)})
    except Exception:
        log.warning("Function Checker: could not update its artifact state", exc_info=True)


async def check_all(owner: str, valves, user=None) -> dict:
    from open_webui.models.functions import Functions

    entries, cache = [], {}  # one download for each repository
    for function in await Functions.get_functions():
        if function.id == owner:
            continue
        entry = await check_function(function, valves, user=user, cache=cache)
        if entry is not None:
            entries.append(entry)
    state = {"checked_at": int(time.time()), "functions": entries}
    await write_state(owner, state)
    await publish_state(state)
    if valves.NOTIFY_ADMINS:
        await notify_admins(owner, valves, [e for e in entries if e["status"] in (AVAILABLE, OWPP)])
    return state


async def notify_admins(owner: str, valves, entries: list[dict]) -> None:
    """One inbox message for each admin, once for each new upstream version."""
    if not entries:
        return
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.notifications import emit_changes, insert_notifications
    from open_webui.models.users import Users

    result = await Users.get_users(filter={"roles": ["admin"]})
    admins = [u.id for u in result.get("users", []) if u.role == "admin"]
    if not admins:
        return
    for entry in entries:
        message = (
            f"Function update: {entry['name']} ({entry['id']}) has {entry['upstream']} upstream; "
            f"installed: {entry['installed'] or 'no version'}. See {page_path(valves)}."
        )
        key = f"{owner}:{entry['id']}:{entry['upstream']}"
        try:
            async with get_async_db_context() as db:
                notified = await insert_notifications(
                    recipients={admin: "system.announcement" for admin in admins},
                    event_key=key[:512],
                    data={"message": message[:2000]},
                    db=db,
                )
                await db.commit()
            await emit_changes(notified)
        except Exception as e:
            log.warning("Function Checker: could not notify the admins: %s", e)


# ---- the page ---------------------------------------------------------------------------


def page_path(valves) -> str:
    cleaned = (valves.PAGE_PATH or "").strip().strip("/")
    return "/" + (cleaned or "function-updates")


BADGES = {
    UP_TO_DATE: "ok",
    UPDATED: "ok",
    AVAILABLE: "new",
    OWPP: "new",
    ERROR: "bad",
    SKIPPED: "off",
    NO_FILE: "off",
}


def render(state: dict, valves) -> str:
    def esc(value) -> str:
        return html.escape(str(value)) if value not in (None, "") else "—"

    def link(url: str) -> str:
        if urlsplit(url).scheme in ("http", "https"):
            return f"<a href='{html.escape(url)}' target='_blank' rel='noopener'>{esc(url)}</a>"
        return esc(url)

    def row(e: dict) -> str:
        button, label = "", ""
        if e.get("origin"):
            if e["status"] in (AVAILABLE, ERROR):
                label = "Update"
        elif not e.get("owpp") and e["status"] in (UP_TO_DATE, AVAILABLE, UPDATED, ERROR):
            # Force update: only for a file it can fetch and a function the valves let it touch.
            label = "Force update" if raw_url(e["repository"]) else ""
        if label and valves.ALLOW_UPDATES:
            button = (
                f"<button data-id='{html.escape(e['id'])}' "
                "data-confirm='Install the code from the repository now? It runs with "
                f"admin rights.'>{label}</button>"
            )
        repos = "<br>".join(link(r.strip()) for r in e["repository"].split(","))
        return (
            "<tr>"
            f"<td><strong>{esc(e['name'])}</strong><div class='sub'>{esc(e['id'])} · "
            f"{esc(e['type'])}{'' if e['active'] else ' · off'}</div></td>"
            f"<td class='repo'>{repos}</td>"
            f"<td>{esc(e['installed'])}</td>"
            f"<td>{esc(e['upstream'])}</td>"
            f"<td><span class='badge {BADGES.get(e['status'], 'off')}'>{esc(e['status'])}</span>"
            f"<div class='sub'>{esc(e['detail']) if e['detail'] else ''}</div></td>"
            f"<td>{button}</td>"
            "</tr>"
        )

    # The one place rows are ordered: by the name the page shows, then by id.
    functions = sorted(state.get("functions") or [], key=lambda e: (e["name"].casefold(), e["id"]))
    rows = "".join(row(e) for e in functions) or (
        "<tr><td colspan='6' class='sub'>No function names a git repository.</td></tr>"
    )
    checked = state.get("checked_at") or 0
    available = sum(e["status"] in (AVAILABLE, OWPP) for e in functions)
    values = {
        "CHECKED": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(checked))
        if checked
        else "never",
        "MODE": "installs updates"
        if valves.AUTO_UPDATE and valves.ALLOW_UPDATES
        else "tells the admins",
        "INTERVAL": str(valves.SYNC_INTERVAL_MINUTES),
        "COUNT": str(len(functions)),
        "AVAILABLE": str(available),
        "ROWS": rows,
        "BASE": json.dumps(page_path(valves)).replace("<", "\\u003c"),
    }
    # One pass, so text inside a value (a function named "__ROWS__") is never filled in.
    return re.sub(r"__([A-Z_]+)__", lambda m: values.get(m.group(1), m.group(0)), _INDEX)


async def _valves():
    # Read on every request: a saved valve must reach the next check and the next page view,
    # and plugin_stored_valves caches a read only while its ttl lasts.
    return await plugin_stored_valves(Event.Valves)


async def _page(user: PluginAdmin):  # admins only: it installs code that runs with admin rights
    valves = await _valves()
    return HTMLResponse(render(await read_state(PLUGIN_FUNCTION_ID), valves))


async def _check_now(user: PluginAdmin):
    valves = await _valves()
    state = await check_all(PLUGIN_FUNCTION_ID, valves, user=user)
    return {"checked_at": state["checked_at"], "functions": len(state["functions"])}


async def _force_update(function_id: str, user: PluginAdmin):
    from open_webui.models.functions import Functions

    valves = await _valves()
    if not valves.ALLOW_UPDATES:
        raise HTTPException(403, "installing updates is off: turn on the ALLOW_UPDATES valve")
    function = await Functions.get_function_by_id(function_id)
    if function is None or function_id == PLUGIN_FUNCTION_ID:
        raise HTTPException(404, f"no function {function_id}")
    reason = scope(function_id, valves)
    if reason:
        raise HTTPException(409, f"{function_id} is {reason}")
    entry = await check_function(function, valves, force=True, user=user)
    if entry is None or entry["status"] == NO_FILE:
        raise HTTPException(409, f"{function_id} names no file to install from")
    if entry["status"] == SKIPPED:
        raise HTTPException(409, f"{function_id}: {entry['detail']}")
    if entry["owpp"] and not entry["origin"] and entry["status"] != ERROR:
        raise HTTPException(409, f"{function_id}: {entry['detail'] or 'update it with owpp'}")
    state = await read_state(PLUGIN_FUNCTION_ID)
    others = [e for e in state.get("functions") or [] if e.get("id") != function_id]
    state["functions"] = [*others, entry]
    await write_state(PLUGIN_FUNCTION_ID, state)
    if entry["status"] == ERROR:
        raise HTTPException(502, entry["detail"])
    return entry


def mount(app, valves) -> None:
    path = page_path(valves)
    router = APIRouter()
    router.add_api_route(path, _page, methods=["GET"], include_in_schema=False)
    router.add_api_route(f"{path}/check", _check_now, methods=["POST"], include_in_schema=False)
    router.add_api_route(
        f"{path}/update/{{function_id}}", _force_update, methods=["POST"], include_in_schema=False
    )
    # Every route is admin-only. Mounting again replaces the earlier mount, even at a new path.
    plugin_mount(app, router, path, access="admin")


class Event(PluginScheduledSync):  # event / repeat: the jobs library
    class Valves(BaseModel):
        PAGE_PATH: str = Field(
            default="/function-updates",
            description="URL path of the admin page that lists the functions and their state.",
        )
        REPO_KEYS: str = Field(
            default="git_url, repository, source_url",
            description=(
                "Comma-separated header keys that name a function's git repository. The first "
                "key with a value wins."
            ),
        )
        ALLOW_FUNCTIONS: str = Field(
            default="",
            description=(
                "Comma-separated function ids to check, such as my_filter or vision_*. "
                "Empty checks all."
            ),
        )
        BLOCK_FUNCTIONS: str = Field(
            default="",
            description=(
                "Comma-separated function ids to never check or update, such as pinned_*. "
                "It wins over ALLOW_FUNCTIONS."
            ),
        )
        ALLOW_UPDATES: bool = Field(
            default=False,
            description=(
                "Let admins install updates from the page (the Update and Force update "
                "buttons), and let AUTO_UPDATE install them. Off by default: the function "
                "only reports which functions are out of date. Installing runs code from the "
                "internet with admin rights."
            ),
        )
        AUTO_UPDATE: bool = Field(
            default=False,
            description=(
                "Install an update when a check finds one. Off only tells the admins, in "
                "their inbox and on the page."
            ),
        )
        REPO_TOKEN: str = Field(
            default="",
            description=(
                "GitHub token with read access to contents, for private repositories that "
                "owpp deployed from. It is sent only to api.github.com."
            ),
        )
        ACCESS_GROUPS: str = Field(
            default="",
            description=(
                "Group names that get read access to the Function Checker artifact (and its "
                "widget), comma-separated. Read by the plugin runtime at each sync."
            ),
        )
        SHARE_WITH_ADMINS: bool = Field(
            default=True,
            description=(
                "Give each admin read access to the artifact when it is not public (it is not, by default), so the "
                "widget shows for them. Read by the plugin runtime at each sync."
            ),
        )
        NOTIFY_ADMINS: bool = Field(
            default=True,
            description=(
                "Send each admin an inbox message, once for each new upstream version. It "
                "needs notifications turned on."
            ),
        )
        REQUEST_TIMEOUT: int = Field(
            default=15,
            description="HTTP timeout in seconds for each request to a repository.",
        )
        SYNC_INTERVAL_MINUTES: int = Field(
            default=plugin_sync_minutes(),
            description=(
                "How often to check, in minutes. 0 checks only at startup, on enable and when "
                "valves change. The default comes from FUNCTION_UPDATES_MINUTES."
            ),
        )

    def every_replica(self) -> bool:
        from open_webui.models.config import Config

        # Config that is not persistent is in each process's memory, so each must check.
        return not Config.persistent_enabled_for(state_key(self.owner or ""))

    async def sync(self):
        if not self.owner:
            log.warning("Function Checker: cannot tell which function this is; skipping")
            return
        state = await check_all(self.owner, self.valves)
        counts: dict[str, int] = {}
        for entry in state["functions"]:
            counts[entry["status"]] = counts.get(entry["status"], 0) + 1
        log.info("Function Checker: checked %d function(s): %s", len(state["functions"]), counts)

    # Startup, or this function enabled, updated or its valves saved: (re)mount the page.
    @on(
        "system.startup.completed",
        "function.enabling",
        "function.updated",
        "function.valves_updated",
        own=True,
    )
    async def mount_page(self, app):
        if app is not None:
            mount(app, self.valves)
        # Show the last known state in the artifact/widget after a restart or redeploy.
        await publish_state(await read_state(self.owner or PLUGIN_FUNCTION_ID))

# Checks the other functions that name a git repository for updates, on a schedule, and serves
# an admin page with their state and a button to update each one.

from __future__ import annotations

import fnmatch
import hashlib
import html
import json
import logging
import re
import time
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
    plugin_mount,
    plugin_stored_valves,
    plugin_sync_minutes,
    plugin_template_text,
)

log = logging.getLogger(__name__)

_INDEX = plugin_template_text("index.html")  # templates/index.html, filled in per request below

# The largest function file it downloads. Open-WebUI functions are single files.
MAX_BYTES = 2 * 1024 * 1024

SHA = re.compile(rb"([0-9a-f]{40}) HEAD(?:\x00|\n)")

# Statuses, as the page shows them.
UP_TO_DATE = "up to date"
AVAILABLE = "update available"
UPDATED = "updated"
SKIPPED = "skipped"
ERROR = "error"
NO_FILE = "no file"
OWPP = "owpp"  # deployed by owpp from a pinned commit; `owpp pull` moves it
PULLED = "pull requested"  # the instance's owpp updater accepted a pull for it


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


# ---- one check --------------------------------------------------------------------------


def repository_of(manifest: dict, keys: list[str]) -> str:
    for key in keys:
        value = manifest.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


async def check_function(function, valves, *, force: bool = False, user=None) -> dict | None:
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
    repository = repository_of(manifest, patterns(valves.REPO_KEYS))
    if not repository and not sources:
        return None

    entry = {
        "id": function.id,
        "name": function.name,
        "type": function.type,
        "active": bool(function.is_active),
        "installed": str(manifest.get("version") or ""),
        "upstream": "",
        "repository": repository or ", ".join(s.split(" ", 1)[0] for s in sources),
        "owpp": bool(sources),
        "status": "",
        "detail": "",
    }
    reason = scope(function.id, valves)
    if reason:
        return {**entry, "status": SKIPPED, "detail": reason}
    if meta.get("managed_by") and not sources:
        # Also a bundle: the file its header names would replace it without its libraries.
        detail = "owpp deployed it with no pinned source: update it with owpp"
        return {**entry, "status": SKIPPED, "detail": detail}

    timeout = valves.REQUEST_TIMEOUT
    try:
        if sources:
            # owpp built this function from a pinned commit; the bundle cannot be fetched.
            entry["pins"] = dict(sources)
            behind = []
            for label, sha in sources.items():
                git = label.split(" ", 1)[0]
                head = await remote_head(git, timeout)
                if head != sha:
                    behind.append(f"{git} @ {head[:7]}")
            entry["installed"] = ", ".join(sha[:7] for sha in sources.values())
            if not behind:
                return {**entry, "status": UP_TO_DATE, "upstream": entry["installed"]}
            return {
                **entry,
                "status": OWPP,
                "upstream": ", ".join(behind),
                "detail": (
                    "newer commits on the default branch: press Pull upstream"
                    if valves.OWPP_UPDATE_URL.strip()
                    else "newer commits on the default branch: run `owpp pull` and deploy"
                ),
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
        if not (valves.AUTO_UPDATE or force):
            return {**entry, "status": AVAILABLE}
        await install(function, content, user)
        return {
            **entry,
            "installed": entry["upstream"],
            "status": UPDATED,
            "detail": f"was {entry['installed'] or '(none)'}",
        }
    except Exception as e:
        log.warning("Function Updates: %s: %s", function.id, e)
        return {**entry, "status": ERROR, "detail": str(e)}


async def install(function, content: str, user=None) -> None:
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
        meta=FunctionMeta(**meta),
        commit_message="Function Updates: installed from the upstream file",
    )
    request = SimpleNamespace(app=plugin_app())  # the update reads only request.app
    await update_function_by_id(request, function.id, form, actor, None)
    log.info("Function Updates: %s updated", function.id)


# ---- asking the instance's owpp updater --------------------------------------------------


async def dispatch_pull(url: str, entry: dict, valves) -> None:
    """Asks the owpp updater for this instance to pull one function's repositories.

    Only owpp can rebuild a bundle: it needs the plugin folder and its own bundler, and
    neither is in the Open-WebUI process. So the updater runs elsewhere (a job with the
    checkout and `owpp`), and this sends it what it needs to pull.
    """
    import aiohttp

    try:
        extra = json.loads(valves.OWPP_UPDATE_BODY or "{}")
    except ValueError as e:
        raise RuntimeError(f"OWPP_UPDATE_BODY is not JSON: {e}") from e
    if not isinstance(extra, dict):
        raise RuntimeError('OWPP_UPDATE_BODY must be a JSON object, such as {"ref": "main"}')
    payload = {"function": entry["id"], "repositories": entry.get("pins") or {}, **extra}
    headers = {"Content-Type": "application/json"}
    token = valves.OWPP_UPDATE_TOKEN.strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    client_timeout = aiohttp.ClientTimeout(total=valves.REQUEST_TIMEOUT)
    async with (
        aiohttp.ClientSession(timeout=client_timeout, trust_env=True) as session,
        session.post(url, json=payload, headers=headers) as response,
    ):
        if not response.ok:
            said = (await response.text())[:200]
            raise RuntimeError(f"the owpp updater answered HTTP {response.status}: {said}")


async def pull(entry: dict, valves) -> dict:
    """The entry after the owpp updater took the pull, or an error entry when it refused."""
    if entry["status"] == UP_TO_DATE:
        raise HTTPException(409, f"{entry['id']} is at the latest commit of every repository")
    url = valves.OWPP_UPDATE_URL.strip()
    if not url:
        raise HTTPException(
            409, f"{entry['id']} is deployed by owpp: set OWPP_UPDATE_URL to pull it"
        )
    try:
        await dispatch_pull(url, entry, valves)
    except Exception as e:
        log.warning("Function Updates: the owpp updater refused %s: %s", entry["id"], e)
        return {**entry, "status": ERROR, "detail": str(e)}
    return {
        **entry,
        "status": PULLED,
        "detail": "the owpp updater took it: the new commits arrive when it deploys",
    }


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


async def check_all(owner: str, valves, user=None) -> dict:
    from open_webui.models.functions import Functions

    entries = []
    for function in await Functions.get_functions():
        if function.id == owner:
            continue
        entry = await check_function(function, valves, user=user)
        if entry is not None:
            entries.append(entry)
    state = {"checked_at": int(time.time()), "functions": entries}
    await write_state(owner, state)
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
            log.warning("Function Updates: could not notify the admins: %s", e)


# ---- the page ---------------------------------------------------------------------------


def page_path(valves) -> str:
    cleaned = (valves.PAGE_PATH or "").strip().strip("/")
    return "/" + (cleaned or "function-updates")


BADGES = {
    UP_TO_DATE: "ok",
    UPDATED: "ok",
    AVAILABLE: "new",
    OWPP: "new",
    PULLED: "new",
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
        button = ""
        if e.get("owpp"):
            # A bundle can only be rebuilt by owpp, so the button asks the instance's updater.
            if e["status"] == OWPP and valves.OWPP_UPDATE_URL.strip():
                button = (
                    f"<button data-id='{html.escape(e['id'])}' "
                    "data-confirm='Ask the owpp updater to pull this repository now? It runs "
                    "owpp outside Open-WebUI; the deploy follows its own review.'>"
                    "Pull upstream</button>"
                )
        elif e["status"] in (UP_TO_DATE, AVAILABLE, UPDATED, ERROR) and raw_url(e["repository"]):
            # Force update: only for a file it can fetch and a function the valves let it touch.
            button = (
                f"<button data-id='{html.escape(e['id'])}' "
                "data-confirm='Install the upstream code of this function now? It runs with "
                "admin rights.'>Force update</button>"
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
    owpp = (
        "owpp-deployed functions are pulled through OWPP_UPDATE_URL."
        if valves.OWPP_UPDATE_URL.strip()
        else "owpp-deployed functions are only reported: set OWPP_UPDATE_URL to pull them."
    )
    values = {
        "CHECKED": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(checked))
        if checked
        else "never",
        "MODE": "installs updates" if valves.AUTO_UPDATE else "tells the admins",
        "OWPP": owpp,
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
    if entry["owpp"] and entry["status"] != ERROR:
        entry = await pull(entry, valves)  # 409 without an updater, or when nothing is newer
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
        AUTO_UPDATE: bool = Field(
            default=False,
            description=(
                "Install an update when a check finds one. Off only tells the admins, in "
                "their inbox and on the page."
            ),
        )
        OWPP_UPDATE_URL: str = Field(
            default="",
            description=(
                "URL of this instance's owpp updater, which runs `owpp pull` and its deploy. "
                "With it, an owpp-deployed function behind its pin gets a Pull upstream "
                "button. Empty only reports those. Never called on a schedule."
            ),
        )
        OWPP_UPDATE_TOKEN: str = Field(
            default="",
            description="Bearer token sent to OWPP_UPDATE_URL, when it needs one.",
        )
        OWPP_UPDATE_BODY: str = Field(
            default="{}",
            description=(
                "JSON object to add to the request OWPP_UPDATE_URL receives. GitHub's "
                'workflow dispatch wants {"ref": "main"}.'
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
            log.warning("Function Updates: cannot tell which function this is; skipping")
            return
        state = await check_all(self.owner, self.valves)
        counts: dict[str, int] = {}
        for entry in state["functions"]:
            counts[entry["status"]] = counts.get(entry["status"], 0) + 1
        log.info("Function Updates: checked %d function(s): %s", len(state["functions"]), counts)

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

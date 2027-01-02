# The dashboard of all boards of a user on a screen of Open WebUI Portal
# (https://github.com/open-webui/portal), which Open-WebUI reaches as an MCP server. The page on the screen
# stays the same. It reads a store of the Portal, and Banjo only changes that store. So a screen that shows
# something else by now keeps it.

from __future__ import annotations

import asyncio
import logging
from itertools import zip_longest
from typing import Any

from pydantic import BaseModel, Field

from owpp.lib import PLUGIN_ID, plugin_app, plugin_background, plugin_template_text

from shared.agent import at_work, current_reply
from shared.boards import (
    COLUMNS,
    DATA_KEY,
    NEW_IN,
    Board,
    BoardError,
    boards_of,
    by_age,
    change_stored,
    claimed,
    now,
)
from shared.cards import board_tasks, is_alive, own_column
from shared.owner import call_tool, owner_request

log = logging.getLogger(__name__)

DASHBOARD_PAGE = "portal.html"
PORTAL_TOOLS = {"get_portal", "set_portal", "list_stores", "create_store", "update_store"}
PORTAL_PATIENCE = 30  # seconds for one answer: Open-WebUI itself sets no limit
ROWS_AT_MOST = 30  # entries of one list: a screen shows fewer
LISTS = ("needs", "work", "incoming", "reviews")
NEED_SAYS = {
    "start": "start its agent",
    "question": "has a question",
    "approval": "needs your approval",
    "failure": "stopped",
    "review": "needs your review",
}


class Dashboard(BaseModel):
    """Where a user has the dashboard, kept in their own user valves. They have one, for all their boards."""

    server: str = ""  # the MCP server that is the Portal. Empty: there is no dashboard.
    store: str = ""  # what the page reads
    screens: dict[str, str] = Field(default_factory=dict)  # those that got the page: names by id
    problem: str = ""  # why the last update failed


async def dashboard_of(user_id: str) -> Dashboard:
    from open_webui.models.functions import Functions

    stored = await Functions.get_user_valves_by_id_and_user_id(PLUGIN_ID, user_id) or {}
    return Dashboard(**(stored.get("portal") or {}))


async def keep_dashboard(user_id: str, kept: Dashboard) -> None:
    def change(stored: dict[str, Any]) -> None:
        stored["portal"] = kept.model_dump()

    await change_stored(user_id, change)


async def ask_portal(user, server: str, tool: str, **arguments: Any) -> Any:
    """One tool of the Portal. Its error is one that the user can act on."""
    source = {"type": "mcp", "server_id": server, "name": tool}
    try:
        return await asyncio.wait_for(call_tool(user, source, **arguments), PORTAL_PATIENCE)
    except Exception as e:
        raise BoardError(f"The Portal did not do {tool}: {str(e) or type(e).__name__}") from e


async def mcp_servers(user) -> list[str]:
    """The ids of the MCP servers that are on. Who may use one shows when it is connected."""
    from open_webui.models.config import Config
    from open_webui.utils.tools import get_tether_tool_servers

    ids = [
        (server.get("info") or {}).get("id")
        for server in await Config.get("tool_server.connections", []) or []
        if server.get("type") == "mcp" and (server.get("config") or {}).get("enable")
    ]
    ids += [f"tether:{server['id']}" for server in await get_tether_tool_servers(user, "mcp")]
    return [id for id in ids if id]


async def is_portal(user, server: str) -> bool:
    from open_webui.utils.tools import connect_mcp_server

    async def look() -> bool:
        extra = {"__metadata__": {}}
        connected = await connect_mcp_server(await owner_request(user), server, user, extra)
        if not connected:  # it is not for this user
            return False
        client, specs = connected
        await client.disconnect()
        return {spec["name"] for spec in specs} >= PORTAL_TOOLS

    try:
        return await asyncio.wait_for(look(), PORTAL_PATIENCE)
    except Exception as e:  # another server that is down must not hide the Portal
        log.info("Banjo: the MCP server %s did not answer: %s", server, e)
        return False


async def find_screens(user) -> list[dict]:
    """The screens that are on now, of every Portal of the user. Its tools tell a Portal, not its name."""
    ids = await mcp_servers(user)
    found = await asyncio.gather(*(is_portal(user, id) for id in ids))
    portals = [id for id, yes in zip(ids, found, strict=True) if yes]
    if not portals:
        raise BoardError(
            "No Portal found. An admin adds it to Open-WebUI as an MCP server, and it must be on, "
            "reachable, and shared with you."
        )
    shown_on = (await dashboard_of(user.id)).server
    portals.sort(key=lambda id: id != shown_on)  # two connections can lead to one Portal
    answers = await asyncio.gather(
        *(ask_portal(user, server, "get_portal") for server in portals), return_exceptions=True
    )
    problems = [answer for answer in answers if isinstance(answer, BaseException)]
    if len(problems) == len(answers):
        raise problems[0]
    screens: dict[str, dict] = {}
    for server, answer in zip(portals, answers, strict=True):
        for device in [] if isinstance(answer, BaseException) else answer.get("devices") or []:
            if device.get("screen"):
                name = device.get("name") or device["id"]
                screens.setdefault(
                    device["id"], {"portal": server, "id": device["id"], "name": name}
                )
    return list(screens.values())


def page_mark(user) -> str:
    """What tells the page of this user from everything else that a screen can show."""
    return f'<meta name="banjo" content="{user.id}">'


async def shows_page(user, server: str, screen: str) -> bool:
    shown = await ask_portal(user, server, "get_portal", device=screen)
    return page_mark(user) in (shown.get("content") or "")


async def works_in(chat_id: str | None) -> bool:
    """Whether an agent works in the chat, also one that the owner started there."""
    reply = await current_reply(chat_id)
    return bool(reply) and await at_work(chat_id, reply)


async def dashboard(board: Board) -> dict:
    """What the page shows of one board. Anybody near the screen can read it, so it has the titles, and not the
    questions of the agents or the reasons of a failure. Without null: the Portal takes that as a removal."""
    tasks = await board_tasks(board.folder_id)
    names = {column["id"]: column["name"] for column in COLUMNS}
    needs, work, incoming, reviews = [], [], [], []
    for _, task in sorted(tasks.items(), key=lambda item: by_age(item[0])):
        kept, column = task.data[DATA_KEY], own_column(task)
        need = kept.get("needs")
        row = {"title": task.title, "column": task.status}  # the page knows the columns by id
        for pull, review in (kept.get("reviews") or {}).items():
            if review.get("asked"):
                says = "ready for you"
                if review.get("waits"):  # for its checks, a draft, another review or a limit
                    says = "not ready yet"
                elif await works_in(review.get("chat")):
                    says = "an agent reads it"
                reviews.append({"title": f"Pull request #{pull} for {task.title}", "says": says})
        if need:
            says = NEED_SAYS.get(need["kind"], need["kind"])
            needs.append({**row, "says": says, "since": need["since"]})
        if column in ("in-progress", "in-review"):
            says = names[column]
            if need:
                says += ", needs you"
            elif column == "in-progress" and (is_alive(task) or await works_in(kept.get("chat"))):
                says, row["state"] = "Agent at work", "busy"
            elif column == "in-review" and (kept.get("look") or {}).get("state") == "running":
                says, row["state"] = f"{says}, checks run", "checks"
            work.append({**row, "says": says})
        elif not need and task.status in (*NEW_IN, "blocked"):
            incoming.append({**row, "says": names[task.status]})
    needs.sort(key=lambda row: row["since"])  # the longest wait first, as in the status
    incoming.reverse()  # the newest first: that is the one to notice
    statuses = [task.status for task in tasks.values()]
    lists = zip(LISTS, (needs, work, incoming, reviews), strict=True)
    return {
        "id": board.folder_id,
        "repo": board.repo,
        "columns": [
            {"id": column["id"], "name": column["name"], "count": statuses.count(column["id"])}
            for column in COLUMNS
        ],
        **{name: {"count": len(rows), "rows": rows[:ROWS_AT_MOST]} for name, rows in lists},
    }


def together(shown: list[dict]) -> dict:
    """All boards as one. Each row says its project, because two projects can have the same number."""
    names = [board["repo"].split("/")[-1] for board in shown]
    merged = {}
    for name in LISTS:
        rows = [
            [
                {**row, "project": short if names.count(short) == 1 else board["repo"]}
                for row in board[name]["rows"]
            ]
            for board, short in zip(shown, names, strict=True)
        ]
        # In turns, so that a project with many tasks does not hide the others.
        mixed = [row for turn in zip_longest(*rows) for row in turn if row]
        if name == "needs":
            mixed.sort(key=lambda row: row["since"])
        count = sum(board[name]["count"] for board in shown)
        merged[name] = {"count": count, "rows": mixed[:ROWS_AT_MOST]}
    columns = [
        {**same[0], "count": sum(column["count"] for column in same)}
        for same in zip(*(board["columns"] for board in shown), strict=True)
    ]
    return {"id": "all", "repo": "All projects", "columns": columns, **merged}


async def overview(user) -> dict:
    """What the store has: each board, and before them all of them together, if there is more than one.
    The Portal replaces a list as a whole, so a board that is gone does not stay in it."""
    boards = sorted(await boards_of(user), key=lambda board: board.repo.lower())
    shown = [await dashboard(board) for board in boards]
    names = [board.repo.lower() for board in boards]
    for board, view in zip(boards, shown, strict=True):
        # Two sites can have a repository with the same name.
        if names.count(board.repo.lower()) > 1:
            view["repo"] = board.page.split("://")[-1]
    return {"updated": now(), "boards": [together(shown), *shown] if len(shown) > 1 else shown}


async def stores_of(user, server: str) -> list[dict]:
    found = await ask_portal(user, server, "list_stores")
    return (found.get("result") if isinstance(found, dict) else found) or []


async def fill_store(user, kept: Dashboard, server: str, data: dict) -> str:
    """The user's store on this Portal, with the data in it. One that is there already, such as after the
    dashboard was removed, is used again: a name can be taken only once."""
    name = f"Banjo: all projects {user.id[:8]}"  # at most 64 characters
    stores = await stores_of(user, server)
    found = next((s for s in stores if s["id"] == kept.store), None) or next(
        (s for s in stores if s["name"].lower() == name.lower()), None
    )
    if found:
        await ask_portal(user, server, "update_store", store=found["id"], data=data)
        return found["id"]
    return (await ask_portal(user, server, "create_store", name=name, data=data))["id"]


async def show_on(user, wanted: str, first: Board | None = None) -> dict:
    """Put the dashboard on a screen, in place of what it shows. It opens with the board `first`, or with
    all boards."""
    screens = await find_screens(user)
    found = [s for s in screens if wanted.strip().lower() in (s["id"], s["name"].lower())]
    if len(found) != 1:
        problem = "Several screens have that name. Use an id" if found else f"No screen {wanted}"
        names = ", ".join(f"{s['name']} ({s['id']})" for s in screens) or "none"
        raise BoardError(f"{problem}. The screens that are on: {names}.")
    [screen] = found
    async with claimed(f"portal:{user.id}"):
        kept = await dashboard_of(user.id)
        if kept.server and kept.server != screen["portal"]:
            raise BoardError("The dashboard is on another Portal. Remove it there first.")
        data = await overview(user)
        if not data["boards"]:
            raise BoardError("You have no board yet. Make one first.")
        store = await fill_store(user, kept, screen["portal"], data)
        mark = page_mark(user)
        if first:
            mark += f'<meta name="banjo-first" content="{first.folder_id}">'
        page = plugin_template_text(DASHBOARD_PAGE).replace("<!-- mark -->", mark)
        where = {"device": screen["id"], "stores": {"board": {"id": store, "access": "read"}}}
        try:
            await ask_portal(user, screen["portal"], "set_portal", content=page, **where)
        except BoardError:  # only the answer can be lost: a page that nobody knows of would stay
            if not await shows_page(user, screen["portal"], screen["id"]):
                raise
        names = {**kept.screens, screen["id"]: screen["name"]}
        await keep_dashboard(
            user.id, Dashboard(server=screen["portal"], store=store, screens=names)
        )
    return {
        "shown_on": screen["name"],
        "opens_with": first.repo if first else "all projects",
        "next": "It follows all boards of the user by itself from now on, also new ones. With more than "
        "one board, a list on the screen changes the project.",
    }


async def remove_from(user) -> dict:
    """Empty the store, and clear the screens that still show the dashboard. When the store cannot be
    emptied, Banjo keeps the dashboard, so that the owner can try again: the titles are still there.
    Only an admin of the Portal can delete a store."""
    async with claimed(f"portal:{user.id}"):
        kept = await dashboard_of(user.id)
        if not kept.server:
            raise BoardError("You have no dashboard on a Portal.")
        left = []
        if kept.server in await mcp_servers(user):
            if any(s["id"] == kept.store for s in await stores_of(user, kept.server)):
                empty = {"updated": None, "boards": None}
                await ask_portal(user, kept.server, "update_store", store=kept.store, data=empty)
            for id, name in kept.screens.items():
                try:
                    if await shows_page(user, kept.server, id):
                        await ask_portal(user, kept.server, "set_portal", device=id, content=None)
                except BoardError as e:  # such as a screen that is gone. The page there is empty.
                    left.append(f"{name}: {e}")
        else:
            left.append("The Portal is no longer in Open-WebUI, so nothing was changed there.")
        await keep_dashboard(user.id, Dashboard())
    answer = {
        "dashboard": "removed",
        "next": "Its store stays on the Portal. Delete it there in Admin > Stores.",
    }
    return answer | ({"not_cleared": left} if left else {})


def queued_dashboards() -> set[str]:
    """The users whose update did not start yet. The server keeps it: a deploy replaces this module."""
    state = plugin_app().state
    if not hasattr(state, "banjo_portal"):
        state.banjo_portal = set()
    return state.banjo_portal


async def refresh_dashboard(user) -> None:
    """Bring the dashboard up to date, in the background: no step of a board waits for a screen. Many
    changes in a row make one or two updates."""
    if user.id not in queued_dashboards() and (await dashboard_of(user.id)).server:
        queued_dashboards().add(user.id)
        plugin_background(send_dashboard(user))


async def send_dashboard(user) -> None:
    try:
        async with claimed(f"portal:{user.id}"):  # the last one to look is the last to write
            queued_dashboards().discard(user.id)  # what changes from here on needs another look
            kept = await dashboard_of(user.id)
            if not kept.server:
                return
            problem, data = "", await overview(user)
            try:
                await ask_portal(user, kept.server, "update_store", store=kept.store, data=data)
            except BoardError as e:  # the next change or sync tries again
                problem = str(e)
                log.warning("Banjo: the dashboard: %s", e)
            if problem != kept.problem:
                await keep_dashboard(user.id, kept.model_copy(update={"problem": problem}))
    except Exception:
        queued_dashboards().discard(user.id)
        log.warning("Banjo: the dashboard was not updated", exc_info=True)

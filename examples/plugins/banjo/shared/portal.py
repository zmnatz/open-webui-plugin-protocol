# The dashboard of a board on a screen of Open WebUI Portal (https://github.com/open-webui/portal), which
# Open-WebUI reaches as an MCP server. The page on the screen stays the same. It reads a store of the
# Portal, and the board only changes that store. So a screen that shows something else by now keeps it.

from __future__ import annotations

import asyncio
import logging
from typing import Any

from owpp.lib import plugin_app, plugin_template_text

from shared.boards import (
    COLUMNS,
    DATA_KEY,
    NEW_IN,
    Board,
    BoardError,
    by_age,
    change_board,
    claimed,
    in_background,
    load_boards,
    now,
)
from shared.cards import board_tasks, is_alive, own_column
from shared.owner import call_tool, owner_request

log = logging.getLogger(__name__)

DASHBOARD_PAGE = "portal.html"
PORTAL_TOOLS = {"get_portal", "set_portal", "list_stores", "create_store", "update_store"}
PORTAL_PATIENCE = 30  # seconds for one answer: Open-WebUI itself sets no limit
SEND_AGAIN = 240  # seconds after which the same data goes out again, so that its time shows a board that is alive
ROWS_AT_MOST = 30  # entries of one list: a screen shows fewer
NEED_SAYS = {
    "start": "start its agent",
    "question": "has a question",
    "approval": "needs your approval",
    "failure": "stopped",
    "review": "needs your review",
}


async def ask_portal(user, server: str, tool: str, **arguments: Any) -> Any:
    """One tool of the Portal. Its error is one that the user can act on."""
    source = {"type": "mcp", "server_id": server, "name": tool}
    try:
        return await asyncio.wait_for(call_tool(user, source, **arguments), PORTAL_PATIENCE)
    except Exception as e:
        raise BoardError(f"The Portal did not do {tool}: {str(e) or type(e).__name__}") from e


async def find_portals(user) -> list[str]:
    """The MCP servers that this user can use and that are a Portal. Its tools tell, not its name."""
    from open_webui.models.config import Config
    from open_webui.utils.tools import get_tether_tool_servers

    ids = [
        (server.get("info") or {}).get("id")
        for server in await Config.get("tool_server.connections", []) or []
        if server.get("type") == "mcp" and (server.get("config") or {}).get("enable")
    ]
    ids += [f"tether:{server['id']}" for server in await get_tether_tool_servers(user, "mcp")]
    ids = [id for id in ids if id]
    found = await asyncio.gather(*(is_portal(user, id) for id in ids))
    return [id for id, yes in zip(ids, found, strict=True) if yes]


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
    """The screens that are on now, of every Portal of the user."""
    portals = await find_portals(user)
    if not portals:
        raise BoardError(
            "No Portal found. An admin adds it to Open-WebUI as an MCP server, and it must be on, "
            "reachable, and shared with you."
        )
    answers = await asyncio.gather(*(ask_portal(user, server, "get_portal") for server in portals))
    return [
        {"portal": server, "id": device["id"], "name": device.get("name") or device["id"]}
        for server, answer in zip(portals, answers, strict=True)
        for device in answer.get("devices") or []
        if device.get("screen")
    ]


def page_mark(board: Board) -> str:
    """What tells the page of this board from everything else that a screen can show."""
    return f'<meta name="banjo" content="{board.folder_id}">'


async def dashboard(board: Board) -> dict:
    """What the page shows. Anybody near the screen can read it, so it has the titles, and not the
    questions of the agents or the reasons of a failure. Without null: the Portal takes that as a removal."""
    tasks = await board_tasks(board.folder_id)
    names = {column["id"]: column["name"] for column in COLUMNS}
    needs, work, incoming, reviews = [], [], [], []
    for _, task in sorted(tasks.items(), key=lambda item: by_age(item[0])):
        kept, column = task.data[DATA_KEY], own_column(task)
        need = kept.get("needs")
        row = {"title": task.title}
        for pull, review in (kept.get("reviews") or {}).items():
            if review.get("asked"):
                says = "waits for its checks" if review.get("waits") else "ready for you"
                reviews.append({"title": f"Pull request #{pull} for {task.title}", "says": says})
        if need:
            says = NEED_SAYS.get(need["kind"], need["kind"])
            needs.append((need["since"], {**row, "says": says}))
        if column in ("in-progress", "in-review"):
            says = names[column]
            if need:
                says += ", needs you"
            elif column == "in-progress" and is_alive(task):
                says = "Agent at work"
            elif (kept.get("look") or {}).get("state") == "running":
                says += ", checks run"
            work.append({**row, "says": says})
        elif not need and task.status in (*NEW_IN, "blocked"):
            incoming.append({**row, "says": names[task.status]})
    needs.sort(key=lambda item: item[0])  # the longest wait first, as in the status
    statuses = [task.status for task in tasks.values()]
    return {
        "repo": board.repo,
        "columns": [
            {"name": column["name"], "count": statuses.count(column["id"])} for column in COLUMNS
        ],
        "needs": [row for _, row in needs][:ROWS_AT_MOST],
        "work": work[:ROWS_AT_MOST],
        "incoming": incoming[:ROWS_AT_MOST],
        "reviews": reviews[:ROWS_AT_MOST],
    }


async def fill_store(user, board: Board, server: str, data: dict) -> str:
    """The board's store on this Portal, with the data in it. One that is there already, such as after the
    dashboard was removed, is used again: a name can be taken only once."""
    name = f"Banjo: {board.repo[:45]} {board.folder_id[:8]}"  # at most 64 characters
    stores = await ask_portal(user, server, "list_stores")
    stores = stores.get("result") if isinstance(stores, dict) else stores
    found = next((s for s in stores or [] if s["id"] == board.portal_store), None) or next(
        (s for s in stores or [] if s["name"].lower() == name.lower()), None
    )
    if found:
        await ask_portal(user, server, "update_store", store=found["id"], data=data)
        return found["id"]
    return (await ask_portal(user, server, "create_store", name=name, data=data))["id"]


async def show_on(user, board: Board, wanted: str) -> dict:
    """Put the dashboard on a screen, in place of what it shows."""
    screens = await find_screens(user)
    found = [s for s in screens if wanted.strip().lower() in (s["id"], s["name"].lower())]
    if len(found) != 1:
        problem = "Several screens have that name. Use an id" if found else f"No screen {wanted}"
        names = ", ".join(f"{s['name']} ({s['id']})" for s in screens) or "none"
        raise BoardError(f"{problem}. The screens that are on: {names}.")
    [screen] = found
    async with claimed(f"portal:{board.folder_id}"):
        board = await board_now(user, board.folder_id) or board
        if board.portal and board.portal != screen["portal"]:
            raise BoardError("The dashboard is on another Portal. Remove it there first.")
        data = {**await dashboard(board), "updated": now()}
        store = await fill_store(user, board, screen["portal"], data)
        await ask_portal(
            user,
            screen["portal"],
            "set_portal",
            device=screen["id"],
            content=plugin_template_text(DASHBOARD_PAGE).replace("<!-- mark -->", page_mark(board)),
            stores={"board": {"id": store, "access": "read"}},
        )
        names = {**board.portal_screens, screen["id"]: screen["name"]}
        await change_board(
            user.id,
            board.folder_id,
            portal=screen["portal"],
            portal_store=store,
            portal_screens=names,
            portal_problem="",
        )
    return {"shown_on": screen["name"], "next": "It follows the board by itself from now on."}


async def remove_from(user, board: Board) -> dict:
    """Clear the screens that still show the dashboard, and empty the store. Only an admin of the Portal
    can delete a store."""
    async with claimed(f"portal:{board.folder_id}"):
        board = await board_now(user, board.folder_id) or board
        if not board.portal:
            raise BoardError("The board has no dashboard on a Portal.")
        left = []
        for id, name in board.portal_screens.items():
            try:
                shown = await ask_portal(user, board.portal, "get_portal", device=id)
                if page_mark(board) in (shown.get("content") or ""):
                    await ask_portal(user, board.portal, "set_portal", device=id, content=None)
            except BoardError as e:  # such as a screen that is gone
                left.append(f"{name}: {e}")
        try:
            empty = dict.fromkeys([*await dashboard(board), "updated"])
            await ask_portal(
                user, board.portal, "update_store", store=board.portal_store, data=empty
            )
        except BoardError as e:
            left.append(f"the store: {e}")
        gone = {"portal": "", "portal_store": "", "portal_screens": {}, "portal_problem": ""}
        await change_board(user.id, board.folder_id, **gone)
    answer = {
        "dashboard": "removed",
        "next": "Its store stays on the Portal, and is empty. Delete it there in Admin > Stores.",
    }
    return answer | ({"not_cleared": left} if left else {})


async def board_now(user, folder_id: str) -> Board | None:
    """The board as it is now: a run can be older than its dashboard."""
    return next((b for b in await load_boards(user.id) if b.folder_id == folder_id), None)


def sent_data() -> dict[str, dict]:
    """What this process sent last, by folder. The server keeps it: a deploy replaces this module."""
    state = plugin_app().state
    if not hasattr(state, "banjo_portal"):
        state.banjo_portal = {}
    return state.banjo_portal


async def refresh_dashboard(user, folder_id: str) -> None:
    """Bring the dashboard up to date, in the background: no step of a board waits for a screen. Many
    changes in a row make one or two updates."""
    board = await board_now(user, folder_id)
    if board is None or not board.portal:
        return
    sent = sent_data().setdefault(folder_id, {})
    if not sent.get("waiting"):
        sent["waiting"] = True
        in_background(send_dashboard(user, folder_id, sent))


async def send_dashboard(user, folder_id: str, sent: dict) -> None:
    try:
        async with claimed(f"portal:{folder_id}"):  # the last one to look is the last to write
            sent["waiting"] = False  # what changes from here on needs another look
            board = await board_now(user, folder_id)
            if board is None or not board.portal:
                return
            data = await dashboard(board)
            same = sent.get("data") == data and sent.get("store") == board.portal_store
            if same and not board.portal_problem and now() - sent["at"] < SEND_AGAIN:
                return
            problem = ""
            try:
                update = {**data, "updated": now()}
                await ask_portal(
                    user, board.portal, "update_store", store=board.portal_store, data=update
                )
                sent |= {"data": data, "store": board.portal_store, "at": now()}
            except BoardError as e:  # the next change or sync tries again
                problem = str(e)
                log.warning("Banjo: the dashboard of %s: %s", board.repo, e)
            if problem != board.portal_problem:
                await change_board(user.id, folder_id, portal_problem=problem)
    except Exception:
        log.warning("Banjo: the dashboard was not updated", exc_info=True)
    finally:
        sent["waiting"] = False

# Each user's own old chats, notes, files, canvases and artifacts, at DASHBOARD_PATH. The page
# only lists them. Its buttons call Open-WebUI's own API as the user, so Open-WebUI decides what
# they may archive or delete.

from __future__ import annotations

import html
import re

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from owpp.lib import (
    PluginEvents,
    PluginUser,
    on,
    plugin_mount,
    plugin_stored_valves,
    plugin_template_text,
)

from shared import size_text, stale_data

_INDEX = plugin_template_text("index.html")
_DELETE = {
    "chats": "/api/v1/chats/{}",
    "notes": "/api/v1/notes/{}/delete",
    "files": "/api/v1/files/{}",
    "canvases": "/api/v1/canvases/{}/delete",
    "artifacts": "/api/v1/artifacts/{}/delete",
}


def _link(url: str, title: str) -> str:
    return f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{html.escape(title)}</a>'


def _row(kind: str, item: dict) -> str:
    item_id = html.escape(item["id"])
    archive = (
        f' data-archive="/api/v1/chats/{item_id}/archive"'
        if kind == "chats" and "archived" not in item["flags"]
        else ""
    )
    flags = "".join(f' <span class="flag">{flag}</span>' for flag in item["flags"])
    cells = [
        f'<input type="checkbox" aria-label="Select {html.escape(item["title"])}"'
        f' data-delete="{_DELETE[kind].format(item_id)}"{archive}>',
        _link(item["url"], item["title"]) + flags,
        item["last_changed"],
        f"{item['age_days']} d",
    ]
    if kind == "files":
        chats = ", ".join(_link(c["url"], c["title"]) for c in item["chats"])
        cells += [size_text(item["size"]), chats or "—"]
    return "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"


def _section(kind: str, items: list[dict]) -> str:
    head = f"<h2>{kind.capitalize()} ({len(items)})</h2>"
    if not items:
        return f'<section>{head}<p class="none">No stale {kind}.</p></section>'
    columns = ["Title", "Last changed", "Age"]
    if kind == "files":
        columns = ["Name", "Added", "Age", "Size", "Used in"]
        head = head.replace(")</h2>", f", {size_text(sum(i['size'] for i in items))})</h2>")
    return (
        f'<section data-kind="{kind}">{head}<table><thead><tr>'
        f'<th><input type="checkbox" class="all" aria-label="Select all {kind}"></th>'
        + "".join(f"<th>{column}</th>" for column in columns)
        + "</tr></thead><tbody>"
        + "".join(_row(kind, item) for item in items)
        + "</tbody></table></section>"
    )


async def _page(user: PluginUser, days: int | None = Query(None, ge=1, le=36500)):
    valves = await plugin_stored_valves(Event.Valves, ttl=5)
    days = days or valves.STALE_AFTER_DAYS
    found = await stale_data(user.id, days)
    values = {
        "__DAYS__": str(days),
        "__TOTAL__": str(sum(len(items) for items in found.values())),
        "__SECTIONS__": "".join(_section(kind, items) for kind, items in found.items()),
    }
    # In one pass, so a title that looks like a placeholder stays as it is.
    page = re.sub("|".join(values), lambda m: values[m.group()], _INDEX)
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


class Event(PluginEvents):
    class Valves(BaseModel):
        DASHBOARD_PATH: str = Field(
            default="/stale-data",
            description="URL path where the page is served.",
        )
        STALE_AFTER_DAYS: int = Field(
            default=30,
            ge=1,
            description="What a user has not changed for this many days is stale. Each user can choose another number on the page.",
        )

    # Startup, or this function enabled, updated or its valves saved: (re)mount the route.
    @on(
        "system.startup.completed",
        "function.enabling",
        "function.updated",
        "function.valves_updated",
        own=True,
    )
    async def mount(self, app):
        if app is None:
            return
        path = "/" + (self.valves.DASHBOARD_PATH or "/stale-data").strip().strip("/")
        router = APIRouter()
        # Any signed-in user (PluginUser), who sees only their own data. Mounting again replaces
        # the earlier mount, even at a new path.
        router.add_api_route(path, _page, methods=["GET"], include_in_schema=False)
        plugin_mount(app, router, path)

# Serves the editor, adds it to replies as an artifact and keeps the Excalidraw tool installed.

import asyncio
import json
import re
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from owpp.lib import (
    WritableChat,
    plugin_app,
    plugin_check_token,
    plugin_config,
    plugin_ensure,
    plugin_mount,
    plugin_static_ensure,
    plugin_stored_valves,
    plugin_subscribe,
    plugin_template_text,
    plugin_token,
    plugin_tool_calls,
    plugin_tool_results,
)

from shared import (
    _ID,
    EXCALIDRAW_VERSION,
    MARKER,
    NO_STORE,
    PREFIX,
    Scene,
    _first_json_object,
    _NoChat,
    _text,
    log,
)

# Editor assets: the browser loads React and Excalidraw from esm.sh (no integrity check), or
# from EXCALIDRAW_ASSETS_URL when self-hosted (self-host/build.sh). _editor_page gives the page
# an import map for the source it uses. To upgrade, change EXCALIDRAW_VERSION in shared.py (and
# REACT_VERSION here) with self-host/package.json.
VIEWER = plugin_template_text("viewer.html")
REACT_VERSION = "18.3.1"

# A plain http(s) URL or path, safe inside an HTML attribute and a JS string.
_ASSETS_URL = re.compile(r"(?:https?://|/)[A-Za-z0-9._~:/?#\[\]@!$&()*+,;=%-]*")


# The event stream says "still here" this often when the drawing does not change, so that a
# proxy does not close it. With Redis, it also looks at the drawing this often, in case a notice
# was lost. Without Redis it looks every second: a notice does not reach another worker.
KEEP_ALIVE_SECONDS = 15
CHECK_SECONDS = 1.0


def _event(version: int) -> str:
    return f"data: {json.dumps({'version': version})}\n\n"


async def _scene_events(chat_id: str, tick: float):
    """The drawing's version, as server-sent events: now, and each time it changes."""
    # Listen before the first read: a change in between is then in the notices.
    async with plugin_subscribe(Scene.channel(chat_id), timeout=tick) as notices:
        try:
            sent = (await Scene.read(chat_id))["version"]
        except _NoChat:
            return
        yield _event(sent)
        loop = asyncio.get_running_loop()
        quiet = loop.time()
        async for notice in notices:
            if notice is None:  # a tick: nothing was announced, so look
                try:
                    version = (await Scene.read(chat_id))["version"]
                except _NoChat:
                    return
                new = version != sent
            else:
                version = notice["version"]
                new = version > sent
            if new:
                sent, quiet = version, loop.time()
                yield _event(sent)
            elif loop.time() - quiet >= KEEP_ALIVE_SECONDS:
                quiet = loop.time()
                yield ": keep-alive\n\n"


def _assets_url() -> str:
    """Where this deployment hosts the editor's files (config.yaml: assets_url), or "" for esm.sh."""
    url = str(plugin_config().get("assets_url") or "").strip().rstrip("/")
    if url and not _ASSETS_URL.fullmatch(url):
        log.warning(
            "Excalidraw: assets_url %r is not a plain http(s) URL or path; using esm.sh", url
        )
        return ""
    return url


def _editor_page(token: str) -> str:
    """The editor page for one signed-in view. Its import map and assets come from esm.sh, or
    from the self-hosted build (self-host/build.sh) when assets_url is set."""
    url = _assets_url()
    if url:
        assets = url
        imports = {
            "react": f"{url}/react.js",
            "react-dom/client": f"{url}/react-dom-client.js",
            "@excalidraw/excalidraw": f"{url}/excalidraw.js",
        }
    else:
        excalidraw = f"https://esm.sh/@excalidraw/excalidraw@{EXCALIDRAW_VERSION}"
        react, react_dom = (f"https://esm.sh/{p}@{REACT_VERSION}" for p in ("react", "react-dom"))
        assets = f"{excalidraw}/dist/prod"
        imports = {
            "react": react,
            "react/jsx-runtime": f"{react}/jsx-runtime",
            "react-dom": react_dom,
            "react-dom/client": f"{react_dom}/client",
            "@excalidraw/excalidraw": f"{excalidraw}?external=react,react-dom",
        }
    import_map = json.dumps({"imports": imports}).replace("</", "<\\/")
    return (
        VIEWER.replace("__IMPORT_MAP__", import_map)
        .replace("__ASSETS__", assets)
        .replace("__TOKEN__", token)
    )


def _for_editor(scene: dict) -> dict:
    """What the editor's poll gets: the scene without its bookkeeping (per element)."""
    return {k: v for k, v in scene.items() if k != "written"}


def _reply(body: dict) -> dict | None:
    """The assistant message this outlet run is for."""
    messages = body.get("messages") or []
    target = body.get("id")
    for m in reversed(messages):
        if target and m.get("id") == target:
            return m
    for m in reversed(messages):
        if m.get("role") == "assistant":
            return m
    return None


def _shown(message: dict) -> str:
    """The text of a reply, from content and its structured output."""
    return _text(message.get("content")) + "".join(
        _text(item.get("content"))
        for item in message.get("output") or []
        if item.get("type") == "message"
    )


def _editor_artifact(chat_id: str) -> str:
    """The artifact that opens this chat's editor in the Artifacts panel."""
    src = f"{PREFIX}/view/{quote(chat_id, safe='')}"
    return (
        f'<iframe src="{src}" title="Excalidraw" '
        'style="position:fixed;inset:0;width:100%;height:100%;border:0" '
        'allow="clipboard-read; clipboard-write"></iframe>'
    )


def _marked(text: str) -> bool:
    """Whether `text` is show_excalidraw's result. A coding agent's MCP call wraps it as
    `[{"type": "text", "text": "<the result>"}]`, so the result may be in the `text` of what
    is found first."""
    found = _first_json_object(text)
    if not isinstance(found, dict):
        return False
    inner = found.get("text")
    return found.get(MARKER) is True or (isinstance(inner, str) and _marked(inner))


def _asks_for_editor(output: list[dict]) -> bool:
    """Whether a tool result in this reply is show_excalidraw's."""
    return any(
        item.get("type") == "function_call_output" and _marked(_text(item.get("output")))
        for item in output
    )


class Filter:
    class Valves(BaseModel):
        SESSION_TOKEN_HOURS: int = Field(
            default=12,
            description="How long the editor's API token lasts once the page is opened.",
        )

    def __init__(self):
        self.valves = self.Valves()
        self.mounted = False
        # Global filters load at startup, so the routes are up before any chat; inlet/outlet retry.
        self._mount(plugin_app())

    async def inlet(self, body: dict, __request__=None) -> dict:
        self._ensure(__request__)
        await plugin_ensure()
        return body

    # ------------------------------------------------------ the model's calls
    async def request(
        self,
        body: dict,
        __user__: dict | None = None,
        __metadata__: dict | None = None,
        __chat_id__: str | None = None,
    ) -> dict:
        """Before each call to the model: make the drawing calls the tool answered as recorded,
        and give the model their real results (`sandbox: true` in plugin.yaml)."""
        return await plugin_tool_calls(
            body, __user__=__user__, __metadata__=__metadata__, __chat_id__=__chat_id__
        )

    # ----------------------------------------------------------- artifact
    async def outlet(
        self,
        body: dict,
        __request__=None,
        __user__: dict | None = None,
        __metadata__: dict | None = None,
    ) -> dict:
        self._ensure(__request__)
        # A drawing call that the reply ended before making is made now, and every call's real
        # result goes into the saved reply.
        await plugin_tool_results(body, __user__=__user__, __metadata__=__metadata__)
        message = _reply(body)
        if message is None:
            return body
        output = message.get("output") or []
        chat_id = body.get("chat_id") or (__metadata__ or {}).get("chat_id")
        if not _asks_for_editor(output):
            return body
        if not chat_id or not _ID.fullmatch(chat_id):
            return body
        html = _editor_artifact(chat_id)
        # The panel keeps blocks from every reply, so add the editor only once per chat.
        if any(
            html in _shown(m) for m in body.get("messages") or [] if m.get("role") == "assistant"
        ):
            return body

        text = f"\n\n```html\n{html}\n```"
        message["content"] = (message.get("content") or "") + text
        if output:
            output.append(
                {
                    "type": "message",
                    "id": f"msg_{MARKER}_{len(output)}",
                    "status": "completed",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": text.lstrip()}],
                }
            )
        log.info("Excalidraw: added the editor to message %s", message.get("id"))
        return body

    async def _stored_valves(self) -> "Filter.Valves":
        """Valves are only applied to this instance when a chat runs the
        filter, so read them fresh outside one. A read is reused for a few seconds."""
        return await plugin_stored_valves(self.Valves, ttl=10)

    # ------------------------------------------------------- editor routes
    def _ensure(self, request) -> None:
        if not self.mounted and request is not None:
            self._mount(request.app)

    def _mount(self, app) -> None:
        if app is None:
            return

        async def authorised(chat_id: str, t: str = "") -> str:
            # The API takes the chat-bound token the page was rendered with: only a user who can
            # write to the chat is given one, and it expires.
            if not _ID.fullmatch(chat_id) or not plugin_check_token(t, chat_id):
                raise HTTPException(404, "Not found")
            return chat_id

        page = APIRouter(prefix=PREFIX)
        api = APIRouter(prefix=PREFIX)

        # WritableChat: signed in and allowed to write to this chat.
        @page.get("/view/{chat_id}", response_class=HTMLResponse)
        async def view(chat_id: WritableChat):
            if not _ID.fullmatch(chat_id):
                raise HTTPException(404, "Not found")
            valves = await self._stored_valves()
            token = plugin_token(chat_id, valves.SESSION_TOKEN_HOURS)
            return HTMLResponse(_editor_page(token), headers=NO_STORE)

        @api.get("/api/scenes/{chat_id}")
        async def get_scene(chat_id: str, since: int = -1):
            try:
                scene = await Scene.read(chat_id)
            except _NoChat:
                raise HTTPException(404, "Not found") from None
            if scene["version"] == since:
                return JSONResponse({"changed": False, "version": since}, headers=NO_STORE)
            return JSONResponse({"changed": True, **_for_editor(scene)}, headers=NO_STORE)

        @api.get("/api/scenes/{chat_id}/events")
        async def scene_events(request: Request, chat_id: str):
            try:
                await Scene.read(chat_id)
            except _NoChat:
                raise HTTPException(404, "Not found") from None
            # With Redis a notice reaches every worker. Without it, only this one: look often.
            tick = (
                KEEP_ALIVE_SECONDS if getattr(request.app.state, "redis", None) else CHECK_SECONDS
            )
            return StreamingResponse(
                _scene_events(chat_id, tick),
                media_type="text/event-stream",
                headers={**NO_STORE, "X-Accel-Buffering": "no"},
            )

        @api.post("/api/scenes/{chat_id}")
        async def put_scene(request: Request, chat_id: str):
            try:
                body = json.loads(await request.body())
                elements, client = body["elements"], str(body["client"])
                base = body.get("base")
                if not isinstance(elements, list) or not all(isinstance(e, dict) for e in elements):
                    raise ValueError
                if base is not None and (isinstance(base, bool) or not isinstance(base, int)):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                raise HTTPException(400, "expected {client, elements, base}") from None
            try:
                scene, merged = await Scene.save_from_editor(chat_id, client, elements, base)
            except _NoChat:
                raise HTTPException(404, "Not found") from None
            # Merged with changes made since base: the editor shows the result.
            reply = (
                {"version": scene["version"], "merged": True, "elements": scene["elements"]}
                if merged
                else {"version": scene["version"]}
            )
            return JSONResponse(reply, headers=NO_STORE)

        # The page mount replaces any earlier routes; the API mount uses the token guard.
        plugin_mount(app, page, PREFIX)
        plugin_mount(app, api, PREFIX, name="api", guard=authorised)
        plugin_static_ensure(app)  # static/elements.js: the editor's element repair
        self.mounted = True
        log.info("Excalidraw: mounted %s/*", PREFIX)

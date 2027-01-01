"""A stand-in for Open WebUI Portal (https://github.com/open-webui/portal): an MCP server over HTTP with
the tools that Banjo uses, and the rules of Portal 0.8 for them."""

import secrets
import threading

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError


def merge(old: dict, patch: dict) -> dict:
    """Portal's merge: objects merge, arrays replace, and null removes a key."""
    new = dict(old)
    for key, value in patch.items():
        if value is None:
            new.pop(key, None)
        elif isinstance(value, dict):
            new[key] = merge(new[key] if isinstance(new.get(key), dict) else {}, value)
        else:
            new[key] = value
    return new


class FakePortal:
    def __init__(self, port: int):
        import uvicorn

        self.url = f"http://127.0.0.1:{port}/mcp"
        self.reset()
        server = MCPServer("Portal")
        for tool in (
            self.get_portal,
            self.set_portal,
            self.list_stores,
            self.create_store,
            self.update_store,
        ):
            server.add_tool(tool)
        self.server = uvicorn.Server(
            uvicorn.Config(
                server.streamable_http_app(), host="127.0.0.1", port=port, log_level="error"
            )
        )
        threading.Thread(target=self.server.run, daemon=True).start()

    def reset(self):
        self.down = False
        self.stores: dict[str, dict] = {}
        self.refuses = self.loses = False  # the page, or the answer about it
        self.screens = {
            "a" * 24: {"name": "Office", "screen": True, "content": "<h1>Dinner</h1>"},
            "b" * 24: {"name": "Hall", "screen": True, "content": None},
            "c" * 24: {"name": "Button", "screen": False, "content": None},
        }

    def _check(self):
        if self.down:
            raise ToolError("Portal is down")

    def _device(self, wanted: str) -> str:
        found = [
            id
            for id, screen in self.screens.items()
            if wanted == id or wanted.lower() == screen["name"].lower()
        ]
        if len(found) != 1:
            raise ToolError("Device unavailable")
        return found[0]

    def get_portal(self, device: str | None = None) -> dict:
        self._check()
        ids = [self._device(device)] if device else list(self.screens)
        return {
            "content": self.screens[ids[0]]["content"] if device else None,
            "state": {},
            "revision": 1,
            "devices": [
                {"id": id, **{k: self.screens[id][k] for k in ("name", "screen")}} for id in ids
            ],
        }

    def set_portal(
        self, content: str | None, device: str | None = None, stores: dict | None = None
    ) -> dict:
        self._check()
        if self.refuses:
            raise ToolError("The Portal refused the page")
        if stores and not device:
            raise ToolError("Attach stores to one paired device")
        for store in (stores or {}).values():
            if store["id"] not in self.stores:
                raise ToolError("Store unavailable")
        for id in [self._device(device)] if device else self.screens:
            self.screens[id] |= {"content": content, "stores": stores or {}}
        if self.loses:
            raise ToolError("The connection was lost")
        return {"ok": True, "result": None}

    def list_stores(self) -> list[dict]:
        self._check()
        return [
            {"id": id, "name": store["name"], "access": "write"}
            for id, store in self.stores.items()
        ]

    def create_store(self, name: str, data: dict | None = None) -> dict:
        self._check()
        if len(name) > 64 or name.lower() in {s["name"].lower() for s in self.stores.values()}:
            raise ToolError("This store name is taken")
        id = secrets.token_hex(12)
        self.stores[id] = {"name": name, "data": merge({}, data or {})}
        return {"id": id, "name": name, "access": "write"}

    def update_store(self, store: str, data: dict) -> dict:
        self._check()
        if store not in self.stores:
            raise ToolError("Store unavailable")
        self.stores[store]["data"] = merge(self.stores[store]["data"], data)
        return {"ok": True, "rev": "1"}

    # What the tests read.

    def named(self, name: str) -> dict:
        return self.screens[self._device(name)]

    @property
    def data(self) -> dict:
        """What the one store has."""
        [store] = self.stores.values()
        return store["data"]

    def rows(self, name: str, board: int = 0) -> list[dict]:
        """What one list of the dashboard shows. The first board is the one that the page opens with."""
        return self.data["boards"][board][name]["rows"]

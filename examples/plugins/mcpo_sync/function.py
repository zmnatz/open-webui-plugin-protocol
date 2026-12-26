# Syncs the servers listed in mcpo's /openapi.json into Open-WebUI as OpenAPI tool servers.

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from collections.abc import Collection
from types import SimpleNamespace
from urllib.parse import quote

import aiohttp
from pydantic import BaseModel, Field

from owpp.lib import (
    PluginScheduledSync,
    managed_plan,
    plugin_app,
    plugin_config,
    plugin_fetch_json,
    plugin_sync_markers,
    plugin_sync_minutes,
)

log = logging.getLogger(__name__)

# mcpo's root description lists servers as "- [name](/name/docs)", or "- [name](/prefix/name/docs)"
# with --path-prefix. A name can have a slash or a space.
MCPO_SERVER_LINK = re.compile(r"^\s*- \[(.+)\]\((.*)/docs\)\s*$", re.MULTILINE)

# How often to ask an mcpo that does not answer: it refuses connections until its servers started.
START_TRIES = 10

# Every user may use the server. Open-WebUI 0.14.0 keeps a connection without grants admin-only.
PUBLIC_READ = [{"principal_type": "user", "principal_id": "*", "permission": "read"}]

# The info key that lists the header names a sync wrote, so the next sync knows which are its own.
SYNCED_HEADERS = "synced_headers"


class Event(PluginScheduledSync):  # event / repeat: the jobs library
    class Valves(BaseModel):
        MCPO_BASE_URL: str = Field(
            default="http://mcpo:8000",
            description="Base URL of the mcpo proxy.",
        )
        MCPO_API_KEY: str = Field(
            default="",
            description="mcpo --api-key value, sent as Authorization: Bearer. Empty uses the MCPO_API_KEY environment variable.",
        )
        INCLUDE_SERVERS: str = Field(
            default="",
            description="Comma-separated allowlist of mcpo server names. Empty means all.",
        )
        EXCLUDE_SERVERS: str = Field(
            default="",
            description="Comma-separated denylist of mcpo server names.",
        )
        NAME_SUFFIX: str = Field(
            default="(mcpo)",
            description=(
                "Text after each server name in the tool list. Empty adds none. A name set in "
                "config.yaml has no suffix."
            ),
        )
        PUBLIC_READ: bool = Field(
            default=True,
            description=(
                "Give every synced server a public read grant. Without one Open-WebUI 0.14.0 "
                "keeps the server admin-only. config.yaml access_grants overrides this."
            ),
        )
        ALLOW_PUBLIC_SERVERS: str = Field(
            default="",
            description=(
                "Regular expression for the only server names to make public, such as "
                "time|fetch. It is searched for anywhere in the name, ignoring case. "
                "Empty makes all public."
            ),
        )
        DENY_PUBLIC_SERVERS: str = Field(
            default="",
            description=(
                "Regular expression for server names that are never public, such as "
                "filesystem|^test-. It is searched for anywhere in the name, ignoring case. "
                "Every sync removes their public grant. A server with no other grant is "
                "admin-only. Empty matches none."
            ),
        )
        HEADERS: str = Field(
            default="",
            description=(
                'JSON object of headers for every synced server, such as {"X-Key": '
                '"{{user.variables.mcpo_key}}"}. Open-WebUI fills in the templates for each '
                "user. An Authorization header replaces the mcpo key. Headers added by hand stay."
            ),
        )
        PRUNE_MANAGED: bool = Field(
            default=True,
            description=(
                "Remove previously synced servers that no longer exist in mcpo. A server that "
                "mcpo has but could not start stays."
            ),
        )
        EMPTY_RETRY_SECONDS: int = Field(
            default=30,
            description=(
                "Seconds to wait before asking mcpo again when it does not answer yet (up to 9 "
                "times) or lists no servers (once). 0 does not ask again."
            ),
        )
        REQUEST_TIMEOUT: int = Field(
            default=15,
            description="HTTP timeout in seconds for the mcpo request.",
        )
        SYNC_INTERVAL_MINUTES: int = Field(
            default=plugin_sync_minutes(),
            description=(
                "How often to sync, in minutes. 0 syncs only at startup, on enable and when "
                "valves change. The default comes from MCPO_SYNC_MINUTES."
            ),
        )

    def every_replica(self) -> bool:
        from open_webui.models.config import Config

        # Config that is not persistent is in each process's memory, so each must sync.
        return not Config.persistent_enabled_for("tool_server.connections")

    async def sync(self):
        if not self.owner:  # a missing marker would match, and prune, every hand-made entry
            log.warning("mcpo Sync: cannot tell which function this is; skipping")
            return
        for valve in ("ALLOW_PUBLIC_SERVERS", "DENY_PUBLIC_SERVERS"):
            try:
                re.compile(getattr(self.valves, valve))
            except re.error as e:
                log.error("mcpo Sync: %s is not a regular expression (%s)", valve, e)
                return
        try:
            self._headers()
        except ValueError as e:
            log.error("mcpo Sync: HEADERS %s", e)
            return
        base = self.valves.MCPO_BASE_URL.strip().rstrip("/")
        # The valve wins; otherwise the container's MCPO_API_KEY.
        key = (self.valves.MCPO_API_KEY or os.environ.get("MCPO_API_KEY", "")).strip()
        if not base or not key:
            log.warning("mcpo Sync: MCPO_BASE_URL / MCPO_API_KEY not set; skipping")
            return

        self.latest = this_sync = object()
        try:
            prefix, routes = await self.wait_for_servers(base, key, this_sync)
        except Exception as e:
            log.error("mcpo Sync: failed to list servers from %s: %s", base, e)
            return
        if self.latest is not this_sync:
            return  # a newer sync, perhaps with other valves, does the work
        if not routes:
            # Pruning on an empty list would drop every synced server until the next sync.
            log.warning(
                "mcpo Sync: %s lists no servers; leaving the tool servers as they are", base
            )
            return

        base += prefix
        described = await self.descriptions(base, key, [r for r in routes if self._is_included(r)])
        if self.latest is not this_sync:
            return
        connections = self.build_connections(base, key, routes, described)
        try:
            await self.persist(connections, await self.failed_servers(base, key, routes))
        except Exception as e:
            log.error("mcpo Sync: failed to persist tool servers: %s", e)

    async def wait_for_servers(self, base: str, key: str, this_sync) -> tuple[str, list[str]]:
        """What fetch_servers returns, asked again while mcpo does not answer, and once more when it
        lists no servers. Ends early when a newer sync starts."""
        wait = self.valves.EMPTY_RETRY_SECONDS
        was_empty = False
        for tries_left in reversed(range(START_TRIES)):
            try:
                found = await self.fetch_servers(base, key)
                if found[1] or was_empty or wait <= 0:
                    return found
                was_empty = True
                problem = "lists no servers"
            except aiohttp.ClientConnectionError:
                if wait <= 0 or not tries_left:
                    raise
                problem = "does not answer"
            log.warning("mcpo Sync: %s %s; asking again in %ds", base, problem, wait)
            await asyncio.sleep(wait)
            if self.latest is not this_sync:
                break
        return "", []

    async def fetch_servers(self, base: str, key: str) -> tuple[str, list[str]]:
        """mcpo's --path-prefix, such as "/mcp" or "", and the names of the servers it lists."""
        # The server list is in the root OpenAPI document's description.
        data = await plugin_fetch_json(
            f"{base}/openapi.json", key=key, timeout=self.valves.REQUEST_TIMEOUT
        )
        description = (data.get("info") or {}).get("description") or ""
        prefix, routes = "", []
        for name, path in MCPO_SERVER_LINK.findall(description):
            if re.search(r"[:|]", name):
                log.warning(
                    "mcpo Sync: skipping %s: Open-WebUI cannot use a tool server with : or | in its "
                    "id. Change the name in mcpo's config",
                    name,
                )
            elif path.endswith(f"/{name}"):
                prefix = path.removesuffix(f"/{name}")  # the same for every server
                routes.append(name)
            else:
                log.warning(
                    "mcpo Sync: cannot read mcpo's link to %s (%s); skipping it", name, path
                )
        return prefix, routes

    async def failed_servers(self, base: str, key: str, routes: list[str]) -> set[str]:
        """The synced servers that mcpo does not list but has, or may have. mcpo leaves a server
        that failed to start out of its list, and still answers for it."""
        from open_webui.models.config import Config

        if not self.valves.PRUNE_MANAGED:
            return set()
        mine = plugin_sync_markers()
        infos = [
            connection.get("info") or {}
            for connection in await Config.get("tool_server.connections", []) or []
        ]
        ids = [str(info.get("id")) for info in infos if info.get("managed_by") in mine]
        missing = sorted(
            {
                id_.removeprefix("mcpo-")
                for id_ in ids
                if id_.startswith("mcpo-") and self._is_included(id_.removeprefix("mcpo-"))
            }
            - set(routes)
        )
        gone = await asyncio.gather(*(self.gone_from_mcpo(base, key, route) for route in missing))
        failed = {route for route, is_gone in zip(missing, gone, strict=True) if not is_gone}
        if failed:
            log.warning(
                "mcpo Sync: mcpo does not list these servers, but did not say that they are gone. "
                "They may have failed to start. Their connections stay: %s",
                ", ".join(sorted(failed)),
            )
        return failed

    async def gone_from_mcpo(self, base: str, key: str, route: str) -> bool:
        """Whether mcpo says that it does not have this server. Only a 404 says so."""
        try:
            timeout = aiohttp.ClientTimeout(total=self.valves.REQUEST_TIMEOUT)
            async with (
                aiohttp.ClientSession(timeout=timeout, trust_env=True) as session,
                session.get(
                    f"{base}/{quote(route)}/openapi.json",
                    headers={"Authorization": f"Bearer {key}"},
                ) as response,
            ):
                return response.status == 404
        except (aiohttp.ClientError, TimeoutError):
            return False

    def _is_included(self, route: str) -> bool:
        """Whether INCLUDE_SERVERS and EXCLUDE_SERVERS let this server be synced."""
        allow = self._names(self.valves.INCLUDE_SERVERS)
        return (not allow or route in allow) and route not in self._names(
            self.valves.EXCLUDE_SERVERS
        )

    async def descriptions(self, base: str, key: str, routes: list[str]) -> dict[str, str]:
        """What each server says about itself: the MCP server's instructions, which mcpo puts in
        the server's own OpenAPI document. A server whose document cannot be read keeps the
        description that it has."""
        from open_webui.models.config import Config

        async def ask(route: str) -> str:
            data = await plugin_fetch_json(
                f"{base}/{quote(route)}/openapi.json", key=key, timeout=self.valves.REQUEST_TIMEOUT
            )
            text = (data.get("info") or {}).get("description")
            return text.strip() if isinstance(text, str) else ""

        answers = await asyncio.gather(*(ask(route) for route in routes), return_exceptions=True)
        found = {r: a for r, a in zip(routes, answers, strict=True) if isinstance(a, str)}
        unread = [route for route in routes if route not in found]
        if unread:
            log.warning(
                "mcpo Sync: could not read the descriptions of these servers, so they stay as "
                "they are: %s",
                ", ".join(unread),
            )
            mine = plugin_sync_markers()
            infos = {
                info.get("id"): info
                for connection in await Config.get("tool_server.connections", []) or []
                if (info := connection.get("info") or {}).get("managed_by") in mine
            }
            for route in unread:
                found[route] = str(infos.get(f"mcpo-{route}", {}).get("description") or "")
        return found

    def build_connections(
        self, base: str, key: str, routes: list[str], described: dict[str, str] | None = None
    ) -> list[dict]:
        """The connections to write. `described` has each server's own description."""
        config = plugin_config()
        servers = self._servers()

        suffix = self.valves.NAME_SUFFIX.strip()
        headers = self._headers()

        connections = []
        for route in routes:
            if not self._is_included(route):
                continue
            override = servers.get(route, {})
            grants = override.get("access_grants", config.get("access_grants"))
            if not isinstance(grants, list):
                grants = PUBLIC_READ if self._is_public(route) else []
            connections.append(
                {
                    "url": f"{base}/{quote(route)}",
                    "path": "openapi.json",
                    "type": "openapi",
                    "auth_type": "bearer",
                    "key": key,
                    "config": {
                        "enable": bool(override.get("enable", config.get("enable", True))),
                        # Open-WebUI 0.14.0: no grants means admin-only.
                        "access_grants": grants,
                    },
                    "info": {
                        "id": f"mcpo-{route}",
                        "name": str(override.get("name") or f"{route} {suffix}".rstrip()),
                        "description": str(
                            override.get("description")
                            or (described or {}).get(route)
                            or f"{route} MCP server via mcpo (OpenAPI)"
                        ),
                        "managed_by": self.owner,
                        # The header names this sync wrote; any other header was added by hand.
                        SYNCED_HEADERS: sorted(headers),
                    },
                    **({"headers": dict(headers)} if headers else {}),
                }
            )
        return connections

    @staticmethod
    def _servers() -> dict[str, dict]:
        """config.yaml's overrides by mcpo server name, without the malformed ones."""
        servers = plugin_config().get("servers")
        if not isinstance(servers, dict):
            return {}
        return {
            name: override
            for name, override in servers.items()
            if isinstance(name, str) and isinstance(override, dict)
        }

    def _headers(self) -> dict[str, str]:
        """The HEADERS valve as a dict. Raises ValueError if it is not a JSON object of text."""
        raw = self.valves.HEADERS.strip()
        if not raw:
            return {}
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as e:
            raise ValueError(f"is not JSON ({e})") from None
        if not isinstance(value, dict) or not all(
            isinstance(k, str) and k.strip() and isinstance(v, str) for k, v in value.items()
        ):
            raise ValueError("must be a JSON object of header names and text values")
        return value

    def _is_public(self, route: str) -> bool:
        """Whether the valves give this server the public read grant."""
        v = self.valves
        if not v.PUBLIC_READ:
            return False
        if v.ALLOW_PUBLIC_SERVERS and not re.search(v.ALLOW_PUBLIC_SERVERS, route, re.IGNORECASE):
            return False
        return not self._is_denied(route)

    def _is_denied(self, route: str) -> bool:
        """Whether DENY_PUBLIC_SERVERS matches this server."""
        deny = self.valves.DENY_PUBLIC_SERVERS
        return bool(deny and re.search(deny, route, re.IGNORECASE))

    def _keep_config(self, route: str, saved: dict, built: dict) -> dict:
        """The config for a server that has a saved one: the saved one, with what config.yaml
        declares for this server. A key the saved one lacks, such as the grants of an entry that an
        earlier version wrote, comes from this sync."""
        config = {**built, **saved}
        if "enable" in self._servers().get(route, {}):
            config["enable"] = built.get("enable", True)
        if "access_grants" in built:
            grants = saved.get("access_grants")
            config["access_grants"] = (
                # Even an empty list (admin-only) is a choice.
                self._keep_grants(route, grants, built["access_grants"])
                if isinstance(grants, list)
                else built["access_grants"]
            )
        return config

    def _keep_grants(self, route: str, saved: list, built: list) -> list:
        """The grants for a server that has saved ones: config.yaml's own for the server, or the
        saved ones, without the public grant if DENY_PUBLIC_SERVERS matches."""
        if isinstance(self._servers().get(route, {}).get("access_grants"), list):
            return built
        # A top-level access_grants replaces the valves.
        if isinstance(plugin_config().get("access_grants"), list) or not self._is_denied(route):
            return saved
        return [g for g in saved if not (isinstance(g, dict) and g.get("principal_id") == "*")]

    @staticmethod
    def _names(value: str) -> set[str]:
        return {name.strip() for name in value.split(",") if name.strip()}

    async def persist(self, connections: list[dict], failed: Collection[str] = ()):
        """Write the connections, and prune the others of this sync, except the `failed` servers."""
        from open_webui.models.config import Config

        existing = await Config.get("tool_server.connections", []) or []
        synced_ids = [connection["info"]["id"] for connection in connections]

        mine = plugin_sync_markers()
        owned = {
            (connection.get("info") or {}).get("id")
            for connection in existing
            if (connection.get("info") or {}).get("managed_by") in mine
        }
        if mine:
            owned |= set(synced_ids)  # what it is about to write is its own too
        owned -= {f"mcpo-{route}" for route in failed}  # kept as they are
        decision = managed_plan(
            [(connection.get("info") or {}).get("id") for connection in existing],
            synced_ids,
            owned,
            prune=self.valves.PRUNE_MANAGED,
            take_over=True,
        )
        if not (decision.add or decision.replace or decision.remove):
            return

        kept = [
            connection
            for connection in existing
            if (connection.get("info") or {}).get("id") in decision.keep
        ]
        written_ids = set(decision.add) | set(decision.replace)
        # What an admin set in a connection's config stays, also keys this sync does not know.
        saved_configs = {
            (connection.get("info") or {}).get("id"): connection["config"]
            for connection in existing
            if isinstance(connection.get("config"), dict)
        }
        # Headers an admin added by hand stay. A header this sync wrote before follows HEADERS.
        hand_headers = {}
        for connection in existing:
            info = connection.get("info") or {}
            headers = connection.get("headers")
            if isinstance(headers, dict):
                synced = info.get(SYNCED_HEADERS)
                synced = set(synced) if isinstance(synced, list) else set()
                hand_headers[info.get("id")] = {k: v for k, v in headers.items() if k not in synced}
        written = []
        changed = []
        for connection in connections:
            id_ = connection["info"]["id"]
            if id_ in written_ids:
                if id_ in saved_configs:
                    route = id_.removeprefix("mcpo-")
                    saved = saved_configs[id_]
                    connection["config"] = self._keep_config(
                        route, saved, connection.get("config") or {}
                    )
                    grants = saved.get("access_grants")
                    if (
                        isinstance(grants, list)
                        and connection["config"].get("access_grants") != grants
                    ):
                        changed.append(route)
                headers = {**hand_headers.get(id_, {}), **(connection.get("headers") or {})}
                if headers:
                    connection["headers"] = headers
                written.append(connection)
        await Config.upsert({"tool_server.connections": kept + written})
        await self.refresh_tool_list()
        if changed:
            log.info(
                "mcpo Sync: changed the saved access grants of %s "
                "(from config.yaml or DENY_PUBLIC_SERVERS)",
                ", ".join(changed),
            )
        log.info("mcpo Sync: %d server(s) synced", len(written))

    async def refresh_tool_list(self):
        """Rebuild the tool list that Open-WebUI caches, in Redis too, as the admin's save does."""
        from open_webui.utils.tools import set_tool_servers

        # It reads only request.app. Open-WebUI itself passes a stand-in request at startup.
        await set_tool_servers(SimpleNamespace(app=plugin_app()))

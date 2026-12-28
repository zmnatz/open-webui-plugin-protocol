"""Client for the Portal REST API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import aiohttp
from homeassistant.exceptions import HomeAssistantError
from yarl import URL

TIMEOUT = aiohttp.ClientTimeout(total=15)


class PortalError(HomeAssistantError):
    """Portal could not be reached or refused the request."""


class PortalAuthError(PortalError):
    """The API key is invalid, expired or revoked."""


class PortalForbiddenError(PortalError):
    """The API key may not do this."""


class PortalNotFoundError(PortalError):
    """The viewer is not connected, or the key cannot see it."""


@dataclass(frozen=True, slots=True)
class Viewer:
    """A browser paired with Portal."""

    id: str
    name: str
    connected: bool
    width: int | None = None
    height: int | None = None
    theme: str | None = None


def normalize_url(value: str) -> str:
    """Return the server's base URL from any Portal link a user may paste."""
    url = URL(value.strip())
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError("Not an HTTP URL")
    path = url.path.rstrip("/")
    for suffix in ("/mcp", "/admin", "/viewer"):
        path = path.removesuffix(suffix)
    return str(url.with_path(path).with_query(None).with_fragment(None)).rstrip("/")


class PortalClient:
    """Talk to one Portal server.

    Every write names a viewer. Portal treats a write without one as a broadcast
    that replaces the screen of every viewer the key can reach.
    """

    def __init__(self, session: aiohttp.ClientSession, url: str, key: str) -> None:
        """Initialize the client."""
        self._session = session
        self._url = url
        self._headers = {"X-API-Key": key}
        self._admin = True

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        try:
            async with self._session.request(
                method,
                f"{self._url}{path}",
                headers=self._headers,
                params=params,
                json=json,
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as response:
                if response.status == 200:
                    return await response.json()
                try:
                    detail = (await response.json())["detail"]
                except (aiohttp.ClientError, ValueError, KeyError, TypeError):
                    detail = f"HTTP {response.status}"
                error = {
                    401: PortalAuthError,
                    403: PortalForbiddenError,
                    404: PortalNotFoundError,
                }.get(response.status, PortalError)
                raise error(f"Portal refused the request: {detail}")
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise PortalError(f"Cannot reach Portal: {err or type(err).__name__}") from err

    async def async_viewers(self) -> tuple[dict[str, Viewer], bool]:
        """Return viewers by ID, and whether the list includes offline ones."""
        state = await self._request("GET", "/portal")
        paired: dict[str, Viewer] = {}
        complete = False
        if self._admin:
            try:
                listing = await self._request("GET", "/admin/viewers")
            except PortalForbiddenError:
                # A scoped key only ever sees connected viewers.
                self._admin = False
            else:
                complete = listing["required"]
                paired = {
                    item["id"]: Viewer(item["id"], item["name"], False)
                    for item in listing["paired"]
                }
        connected = {
            item["id"]: Viewer(
                item["id"],
                item["name"] or item["id"][:6],
                True,
                item["width"],
                item["height"],
                item["theme"],
            )
            for item in state["viewers"]
        }
        return paired | connected, complete

    async def async_screen(self, viewer: str) -> str | None:
        """Return the HTML a viewer is showing."""
        return (await self._request("GET", "/portal", params={"viewer": viewer}))["content"]

    async def async_show(self, viewer: str, content: str | None) -> None:
        """Replace a viewer's screen, or clear it with None."""
        await self._request("POST", "/portal", json={"viewer": viewer, "content": content})

    async def async_set_data(self, viewer: str, data: dict[str, Any]) -> None:
        """Send new data to the page on screen without reloading it."""
        await self._request("POST", "/portal/data", params={"viewer": viewer}, json=data)

    async def async_overlay(self, viewer: str, content: str, seconds: float) -> None:
        """Show something on top of the screen for a while."""
        await self._request(
            "POST",
            "/portal",
            json={
                "viewer": viewer,
                "content": content,
                "overlay": True,
                "overlay_id": "home_assistant",
                "duration": seconds,
            },
        )

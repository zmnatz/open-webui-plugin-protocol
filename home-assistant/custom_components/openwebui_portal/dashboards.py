"""Dashboards, and the live values sent to the viewers that show them."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from hashlib import sha256
from typing import Any, TypedDict

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.template.states import TemplateState
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from . import pages
from .api import PortalError, PortalNotFoundError
from .const import DOMAIN, HEARTBEAT, LOGGER, PUSH_COOLDOWN
from .coordinator import PortalCoordinator

# Attributes that hold credentials, or links that contain them.
_SECRET = ("token", "password", "secret", "entity_picture", "stream_source")


@dataclass(slots=True)
class Dashboard:
    """A page and the entities it shows.

    Entities map the name the page uses to an entity ID. When an assistant made
    the dashboard, `assistant` keeps it to the entities exposed to it.
    """

    name: str
    entities: dict[str, str] = field(default_factory=dict)
    html: str | None = None
    note: str | None = None
    clock: bool = True
    assistant: str | None = None

    def render(self) -> str:
        """Return the page to send to Portal."""
        if self.html is not None:
            return pages.custom_page(self.html)
        return pages.tile_page(self.name, list(self.entities), self.note, self.clock)


class Active(TypedDict):
    """What this integration last put on a viewer."""

    dashboard: str
    digest: str


def _digest(content: str) -> str:
    return sha256(content.encode()).hexdigest()


def describe_state(hass: HomeAssistant, state: State) -> dict[str, Any]:
    """Return what a page gets to know about an entity."""
    result: dict[str, Any] = {
        "state": state.state,
        "name": state.name,
        "domain": state.domain,
        "unit": state.attributes.get("unit_of_measurement"),
        "last_changed": state.last_changed.isoformat(),
        "attributes": {
            key: value
            for key, value in state.as_dict()["attributes"].items()
            if not any(secret in key for secret in _SECRET)
        },
    }
    if result["unit"]:
        # Applies the display precision and unit the user chose.
        result["text"] = TemplateState(hass, state, collect=False).state_with_unit
    return result


class DashboardManager:
    """Store dashboards, show them, and push new values."""

    def __init__(self, hass: HomeAssistant, coordinator: PortalCoordinator) -> None:
        """Initialize the manager."""
        self.hass = hass
        self.coordinator = coordinator
        self.client = coordinator.client
        self.dashboards: dict[str, Dashboard] = {}
        self.active: dict[str, Active] = {}
        self._store: Store[dict[str, Any]] = Store(hass, 1, DOMAIN)
        self._lock = asyncio.Lock()
        self._dirty: set[str] = set()
        self._stop_states: Callable[[], None] | None = None
        self._stop_heartbeat: Callable[[], None] | None = None
        self._debouncer = Debouncer(
            hass,
            LOGGER,
            cooldown=PUSH_COOLDOWN,
            immediate=False,
            function=self._async_push_dirty,
            background=True,
        )

    async def async_start(self) -> None:
        """Load saved dashboards and start sending values."""
        await self.hass.async_add_executor_job(pages.load)
        if data := await self._store.async_load():
            self.dashboards = {key: Dashboard(**item) for key, item in data["dashboards"].items()}
            self.active = {
                viewer: item
                for viewer, item in data["active"].items()
                if item["dashboard"] in self.dashboards
            }
        self._track()
        self._stop_heartbeat = async_track_time_interval(
            self.hass, self._async_heartbeat, HEARTBEAT, cancel_on_shutdown=True
        )
        self._mark(self.active)

    @callback
    def async_stop(self) -> None:
        """Stop sending values."""
        self._debouncer.async_shutdown()
        for stop in (self._stop_states, self._stop_heartbeat):
            if stop:
                stop()
        self._stop_states = self._stop_heartbeat = None

    @callback
    def showing(self, viewer: str) -> Dashboard | None:
        """Return the dashboard on a viewer."""
        active = self.active.get(viewer)
        return self.dashboards.get(active["dashboard"]) if active else None

    @callback
    def find(self, name: str) -> Dashboard | None:
        """Find a saved dashboard by name."""
        return self.dashboards.get(slugify(name))

    async def async_save(self, dashboard: Dashboard, viewers: Iterable[str] = ()) -> bool:
        """Save a dashboard and show it on viewers, and on those already showing it.

        Returns True when it replaced one with the same name.
        """
        key = slugify(dashboard.name)
        async with self._lock:
            replaced = key in self.dashboards
            self.dashboards[key] = dashboard
            try:
                for viewer in viewers:
                    await self._async_publish(viewer, key)
                for viewer, active in list(self.active.items()):
                    if viewer in viewers or active["dashboard"] != key:
                        continue
                    try:
                        if await self._async_is_ours(viewer):
                            await self._async_publish(viewer, key)
                    except PortalError as err:
                        LOGGER.warning("Could not update a viewer: %s", err)
            finally:
                await self._async_changed()
        return replaced

    async def async_delete(self, name: str) -> bool:
        """Delete a dashboard, clearing the viewers that show it."""
        key = slugify(name)
        async with self._lock:
            if key not in self.dashboards:
                return False
            for viewer, active in list(self.active.items()):
                if active["dashboard"] != key:
                    continue
                if await self._async_is_ours(viewer):
                    await self.client.async_show(viewer, None)
                self.active.pop(viewer, None)
            del self.dashboards[key]
            await self._async_changed()
        return True

    async def async_show(self, viewer: str, name: str) -> None:
        """Show a saved dashboard on a viewer."""
        async with self._lock:
            await self._async_publish(viewer, slugify(name))
            await self._async_changed()

    async def async_clear(self, viewer: str) -> None:
        """Clear a viewer."""
        async with self._lock:
            await self.client.async_show(viewer, None)
            if self.active.pop(viewer, None):
                await self._async_changed()

    async def _async_publish(self, viewer: str, key: str) -> None:
        dashboard = self.dashboards[key]
        content = dashboard.render()
        await self.client.async_show(viewer, content)
        self.active[viewer] = {"dashboard": key, "digest": _digest(content)}
        await self.client.async_set_data(viewer, self._values(dashboard))

    async def _async_is_ours(self, viewer: str) -> bool:
        """Check that a viewer still shows our page.

        Other agents use the same screens. Portal data has no owner, so sending
        values to their page would replace theirs.
        """
        content = await self.client.async_screen(viewer)
        if content is not None and _digest(content) == self.active[viewer]["digest"]:
            return True
        del self.active[viewer]
        return False

    async def _async_changed(self) -> None:
        self._track()
        self.coordinator.async_update_listeners()
        await self._store.async_save(
            {
                "dashboards": {key: asdict(item) for key, item in self.dashboards.items()},
                "active": self.active,
            }
        )

    @callback
    def _values(self, dashboard: Dashboard) -> dict[str, Any]:
        states: dict[str, Any] = {}
        for name, entity_id in dashboard.entities.items():
            state = self.hass.states.get(entity_id)
            if state and (
                dashboard.assistant is None
                or async_should_expose(self.hass, dashboard.assistant, entity_id)
            ):
                states[name] = describe_state(self.hass, state)
            else:
                states[name] = None
        return {"updated": dt_util.utcnow().isoformat(), "states": states}

    @callback
    def _track(self) -> None:
        if self._stop_states:
            self._stop_states()
            self._stop_states = None
        entities = {
            entity_id
            for viewer in self.active
            if (dashboard := self.showing(viewer))
            for entity_id in dashboard.entities.values()
        }
        if entities:
            self._stop_states = async_track_state_change_event(
                self.hass, entities, self._state_changed
            )

    @callback
    def _state_changed(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        self._mark(
            viewer
            for viewer in self.active
            if (dashboard := self.showing(viewer)) and entity_id in dashboard.entities.values()
        )

    @callback
    def _mark(self, viewers: Iterable[str]) -> None:
        self._dirty.update(viewers)
        if self._dirty:
            self._debouncer.async_schedule_call()

    async def _async_heartbeat(self, _now: datetime) -> None:
        self._mark(self.active)

    async def _async_push_dirty(self) -> None:
        """Send values to the viewers whose entities changed."""
        async with self._lock:
            dirty, self._dirty = self._dirty, set()
            before = len(self.active)
            for viewer in dirty:
                if not (dashboard := self.showing(viewer)):
                    continue
                try:
                    if await self._async_is_ours(viewer):
                        await self.client.async_set_data(viewer, self._values(dashboard))
                except PortalNotFoundError:
                    # Unpaired, or taken away from this key.
                    self.active.pop(viewer, None)
                except PortalError as err:
                    # The next heartbeat tries again.
                    LOGGER.debug("Could not send values to %s: %s", viewer, err)
            if len(self.active) != before:
                await self._async_changed()

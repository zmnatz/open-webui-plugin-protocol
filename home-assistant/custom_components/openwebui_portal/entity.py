"""Base for a viewer's entities."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import PortalConfigEntry
from .api import Viewer
from .const import DOMAIN
from .coordinator import PortalCoordinator


class PortalEntity(CoordinatorEntity[PortalCoordinator]):
    """An entity of one viewer."""

    _attr_has_entity_name = True
    key: str

    def __init__(self, entry: PortalConfigEntry, viewer: Viewer) -> None:
        """Initialize the entity."""
        super().__init__(entry.runtime_data.coordinator)
        self.manager = entry.runtime_data.manager
        self.viewer_id = viewer.id
        self._attr_unique_id = f"{viewer.id}_{self.key}"
        self._attr_translation_key = self.key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, viewer.id)},
            name=viewer.name,
            manufacturer="Open WebUI",
            model="Portal viewer",
        )

    @property
    def viewer(self) -> Viewer | None:
        """Return the viewer's latest status."""
        return self.coordinator.data.get(self.viewer_id)

    @property
    def available(self) -> bool:
        """Return whether Portal still knows the viewer."""
        return super().available and self.viewer is not None


@callback
def async_add_per_viewer(
    entry: PortalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    create: Callable[[PortalConfigEntry, Viewer], Entity],
) -> None:
    """Add an entity for each viewer, now and as more are paired."""
    coordinator = entry.runtime_data.coordinator
    added: set[str] = set()

    @callback
    def add_new() -> None:
        new: Iterable[str] = coordinator.data.keys() - added
        added.intersection_update(coordinator.data)
        added.update(new)
        async_add_entities(create(entry, coordinator.data[i]) for i in new)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))
